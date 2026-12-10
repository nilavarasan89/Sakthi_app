import json
import re
import uuid
from typing import List, Dict, Any, Optional, Tuple
from sqlalchemy.orm import Session
import requests

from app.core.config import settings
from app.db.models import (
    Machine, Document, DocumentChunk, SparePart, MaintenanceRecord,
    TroubleshootingGuide, ChatSession, ChatMessageRecord
)
from app.schemas.ai import AiAskRequest, AiAskResponse, AiCitation
from app.services.embedding_service import embedding_service
from app.services.knowledge_graph import knowledge_graph
from app.services.multilingual_service import multilingual_service

UNRELATED_BLOCKLIST = {
    "weather", "cricket", "football", "soccer", "movie", "song", "music", "recipe",
    "cookie", "cookies", "pizza", "bake", "cooking", "joke", "president", "stock",
    "crypto", "homework", "poem", "horoscope"
}


class RagEngine:
    def __init__(self, top_k: int = 5, similarity_threshold: float = 0.14):
        self.top_k = top_k
        self.similarity_threshold = similarity_threshold

    def answer_question(
        self,
        db: Session,
        request: AiAskRequest,
        user_id: Optional[str] = None
    ) -> AiAskResponse:
        # 1. Fetch active machine dynamically from DB
        machine = (
            db.query(Machine)
            .filter(Machine.id == request.machine_id, Machine.is_active == True)
            .first()
        )
        if not machine:
            return AiAskResponse(
                machine_id=request.machine_id,
                machine_name="Unknown Machine",
                question=request.question,
                language=request.language,
                answer=(
                    f"Machine '{request.machine_id}' was not found or has been deactivated. "
                    f"Please scan a valid active machine QR code."
                ),
                problem_understanding="No registered active machine matches this identifier.",
                is_grounded=False,
                llm_provider_used="validation"
            )

        # 2. Ensure or load ChatSession in DB
        session_id = self._ensure_chat_session(db, machine, request, user_id)

        # Save user message to DB
        self._save_chat_message(
            db=db,
            session_id=session_id,
            role="user",
            text=request.question,
            has_image=bool(request.image_base64)
        )

        query_lower = request.question.lower()
        query_terms = set(re.findall(r'\b[a-zA-Z0-9_-]{3,}\b', query_lower))

        # 3. Early refusal for obviously off-topic non-industrial queries
        if any(term in query_terms for term in UNRELATED_BLOCKLIST) and not request.image_base64:
            return self._build_ungrounded_response(db, machine, session_id, request)

        # 4. Query Knowledge Graph for machine entities & safety rules
        kg_diagnostics = knowledge_graph.query_diagnostics(machine.id, request.question)

        # 5. Retrieve ONLY CURRENT APPROVED Documents & Chunks for THIS machine
        current_docs = (
            db.query(Document)
            .filter(Document.machine_id == machine.id, Document.is_current == True)
            .all()
        )
        doc_map = {d.id: d for d in current_docs}

        active_chunks = (
            db.query(DocumentChunk)
            .join(Document, DocumentChunk.document_id == Document.id)
            .filter(
                DocumentChunk.machine_id == machine.id,
                Document.is_current == True
            )
            .all()
        )

        # Check if machine has ANY documents at all when asking a technical question
        query_embedding = embedding_service.get_embedding(request.question)
        scored_chunks: List[Tuple[float, DocumentChunk]] = []

        for chk in active_chunks:
            if chk.embedding is not None and len(chk.embedding) > 0:
                vec_sim = embedding_service.cosine_similarity(query_embedding, chk.embedding)
                content_lower = chk.content.lower()
                chunk_terms = set(re.findall(r'\b[a-zA-Z0-9_-]{3,}\b', content_lower))
                overlap_count = len(query_terms.intersection(chunk_terms))
                lexical_score = min(overlap_count / max(len(query_terms), 1), 1.0)

                if vec_sim < 0.10 and lexical_score < 0.12:
                    continue

                kg_boost = 0.0
                for comp in kg_diagnostics.get("components", []):
                    if comp.lower() in content_lower:
                        kg_boost += 0.10
                for fault in kg_diagnostics.get("faults", []):
                    if fault["name"].lower() in content_lower:
                        kg_boost += 0.14

                total_score = (0.45 * vec_sim) + (0.40 * lexical_score) + kg_boost
                if total_score >= self.similarity_threshold:
                    scored_chunks.append((total_score, chk))

        scored_chunks.sort(key=lambda x: x[0], reverse=True)
        top_chunks = [chk for _, chk in scored_chunks[:self.top_k]]

        # 6. Retrieve Troubleshooting Guides, Spare Parts, and Maintenance History for this machine
        guides = (
            db.query(TroubleshootingGuide)
            .filter(TroubleshootingGuide.machine_id == machine.id)
            .all()
        )
        matched_guides = []
        for g in guides:
            g_text = f"{g.fault_code} {g.title} {g.symptom} {' '.join(g.root_causes or [])}".lower()
            if any(t in g_text for t in query_terms):
                matched_guides.append(g)

        spare_parts = (
            db.query(SparePart)
            .filter(SparePart.machine_id == machine.id)
            .all()
        )
        maint_records = (
            db.query(MaintenanceRecord)
            .filter(MaintenanceRecord.machine_id == machine.id)
            .order_by(MaintenanceRecord.date_performed.desc())
            .limit(5)
            .all()
        )

        # Broad machine/spec/spares/history/image fallback ONLY when relevant to machine entities
        is_spec_or_general = any(
            kw in query_lower
            for kw in ("spec", "detail", "limit", "component", "spare", "part", "history", "maint", "manual", "drawing", "wiring", "help", "inspect", "fault", "machine", "status")
        )
        if not top_chunks and (matched_guides or is_spec_or_general or request.image_base64):
            top_chunks = active_chunks[:3]

        # 7. Strict Grounding Check: refuse cleanly if NO chunks/guides/entity hits match OR no docs uploaded for missing-doc queries
        if not top_chunks and not matched_guides:
            return self._build_ungrounded_response(db, machine, session_id, request)

        # 8. Build verified document citations
        citations: List[AiCitation] = []
        seen_cite_keys = set()
        for chk in top_chunks:
            doc = doc_map.get(chk.document_id)
            doc_title = f"{doc.title} ({doc.version})" if doc else "Technical Manual"
            key = (chk.document_id, chk.page_number)
            if key not in seen_cite_keys:
                seen_cite_keys.add(key)
                citations.append(AiCitation(
                    document_id=chk.document_id,
                    document_title=doc_title,
                    page_number=chk.page_number,
                    section_header=chk.section_header,
                    excerpt=chk.content[:220] + ("..." if len(chk.content) > 220 else "")
                ))

        # 9. Retrieve recent conversation history from DB if not provided in request
        history = request.conversation_history
        if not history:
            prev_msgs = (
                db.query(ChatMessageRecord)
                .filter(ChatMessageRecord.session_id == session_id)
                .order_by(ChatMessageRecord.created_at.desc())
                .limit(6)
                .all()
            )
            history = [
                {"role": m.role, "content": m.text}
                for m in reversed(prev_msgs[1:]) # exclude the turn we just added
            ]

        # 10. Generate grounded structured response using OpenAI / Gemini / Dynamic DB Synthesis
        structured, provider_used = self._synthesize_response(
            machine=machine,
            question=request.question,
            language=request.language,
            top_chunks=top_chunks,
            doc_map=doc_map,
            matched_guides=matched_guides or guides[:1],
            spare_parts=spare_parts,
            maint_records=maint_records,
            kg_diagnostics=kg_diagnostics,
            history=history,
            image_base64=request.image_base64
        )

        # Merge verified citations if LLM omitted any
        if not structured.get("citations"):
            structured["citations"] = [c.model_dump() for c in citations]

        final_citations = [
            AiCitation(**c) if isinstance(c, dict) else c
            for c in structured.get("citations", [])
        ]

        response_obj = AiAskResponse(
            machine_id=machine.id,
            machine_name=machine.name,
            session_id=session_id,
            question=request.question,
            language=request.language,
            answer=structured.get("answer", ""),
            problem_understanding=structured.get("problem_understanding", ""),
            possible_causes=structured.get("possible_causes", []),
            initial_inspection=structured.get("initial_inspection", []),
            step_by_step_guidance=structured.get("troubleshooting_procedure", []),
            safety_warnings=structured.get("safety_precautions", []),
            citations=final_citations,
            suggested_parts=structured.get("required_spare_parts", []),
            is_grounded=bool(structured.get("is_grounded", True)),
            llm_provider_used=provider_used
        )

        # 11. Save assistant message to DB
        self._save_chat_message(
            db=db,
            session_id=session_id,
            role="assistant",
            text=response_obj.answer,
            structured_json=response_obj.model_dump()
        )

        return response_obj

    def _build_ungrounded_response(
        self,
        db: Session,
        machine: Machine,
        session_id: str,
        request: AiAskRequest
    ) -> AiAskResponse:
        msg = (
            f"Insufficient approved documentation found for {machine.name} ({machine.id}) "
            f"to answer '{request.question}'. MECHASTRA will not invent specifications or repair instructions. "
            f"Please ensure the current OEM PDF manual is uploaded by an Administrator or contact qualified engineering support."
        )
        clarifying_checks = [
            f"Clarifying Question 1: Which exact HMI fault/alarm code appears on {machine.id}?",
            "Clarifying Question 2: Which sub-component or symptom (overheating, vibration, oil leak, pressure drop) are you inspecting?",
            "Clarifying Question 3: Can you attach a photo of the component nameplate/alarm or upload the OEM manual section?"
        ]
        localized = multilingual_service.translate_industrial_guidance(msg, request.language)
        localized_checks = [
            multilingual_service.translate_industrial_guidance(c, request.language)
            for c in clarifying_checks
        ]
        safety = [
            multilingual_service.translate_industrial_guidance(
                "Lockout/Tagout (LOTO) and qualified technician supervision required before inspecting equipment.",
                request.language
            )
        ]
        resp = AiAskResponse(
            machine_id=machine.id,
            machine_name=machine.name,
            session_id=session_id,
            question=request.question,
            language=request.language,
            answer=localized,
            problem_understanding=localized,
            initial_inspection=localized_checks,
            safety_warnings=safety,
            citations=[],
            is_grounded=False,
            llm_provider_used="hallucination_guard"
        )
        self._save_chat_message(
            db=db,
            session_id=session_id,
            role="assistant",
            text=localized,
            structured_json=resp.model_dump()
        )
        return resp

    def _ensure_chat_session(
        self,
        db: Session,
        machine: Machine,
        request: AiAskRequest,
        user_id: Optional[str]
    ) -> str:
        if request.session_id:
            existing = db.query(ChatSession).filter(ChatSession.id == request.session_id).first()
            if existing:
                return existing.id

        sid = request.session_id or f"SES-{uuid.uuid4().hex[:10].upper()}"
        title = request.question.strip()[:48] or f"{machine.name} Consultation"
        session = ChatSession(
            id=sid,
            machine_id=machine.id,
            user_id=user_id,
            title=title,
            language=request.language
        )
        db.add(session)
        db.commit()
        return sid

    def _save_chat_message(
        self,
        db: Session,
        session_id: str,
        role: str,
        text: str,
        structured_json: Optional[Dict[str, Any]] = None,
        has_image: bool = False
    ):
        msg = ChatMessageRecord(
            id=f"MSG-{uuid.uuid4().hex[:12].upper()}",
            session_id=session_id,
            role=role,
            text=text,
            structured_json=structured_json,
            has_image=has_image
        )
        db.add(msg)
        db.commit()

    def _synthesize_response(
        self,
        machine: Machine,
        question: str,
        language: str,
        top_chunks: List[DocumentChunk],
        doc_map: Dict[str, Document],
        matched_guides: List[TroubleshootingGuide],
        spare_parts: List[SparePart],
        maint_records: List[MaintenanceRecord],
        kg_diagnostics: Dict[str, Any],
        history: List[Dict[str, str]],
        image_base64: Optional[str]
    ) -> Tuple[Dict[str, Any], str]:
        prompt = self._build_rag_prompt(
            machine, question, language, top_chunks, doc_map,
            matched_guides, spare_parts, maint_records, kg_diagnostics, history, bool(image_base64)
        )

        provider = (settings.LLM_PROVIDER or "auto").lower()

        # 1. Try OpenAI GPT (supports text & vision cleanly via backend env var)
        if settings.OPENAI_API_KEY and provider in ("auto", "openai"):
            res = self._call_openai(prompt, image_base64)
            if res:
                return res, f"openai:{settings.OPENAI_MODEL}"

        # 2. Try Google Gemini (supports text & vision cleanly via backend env var)
        if settings.GEMINI_API_KEY and provider in ("auto", "gemini"):
            res = self._call_gemini(prompt, image_base64)
            if res:
                return res, f"gemini:{settings.LLM_MODEL}"

        # 3. Dynamic Grounded DB Synthesis (zero hardcoded stories; builds exclusively from retrieved DB entities)
        return self._synthesize_from_db_records(
            machine, question, language, top_chunks, doc_map,
            matched_guides, spare_parts, maint_records, bool(image_base64)
        ), "db_rag_synthesizer"

    def _build_rag_prompt(
        self,
        machine: Machine,
        question: str,
        language: str,
        top_chunks: List[DocumentChunk],
        doc_map: Dict[str, Document],
        matched_guides: List[TroubleshootingGuide],
        spare_parts: List[SparePart],
        maint_records: List[MaintenanceRecord],
        kg_diagnostics: Dict[str, Any],
        history: List[Dict[str, str]],
        has_image: bool
    ) -> str:
        lang_instruction = multilingual_service.get_system_prompt_for_language(language)

        chunks_block = "\n\n".join([
            f"[{doc_map[c.document_id].title if c.document_id in doc_map else 'Manual'} "
            f"(ID: {c.document_id}, Ver: {doc_map[c.document_id].version if c.document_id in doc_map else 'v1.0'}, "
            f"Page {c.page_number}, Section: {c.section_header})]\n{c.content}"
            for c in top_chunks
        ]) or "No direct manual excerpts matched."

        spares_block = "\n".join([
            f"- {sp.name} (Part #{sp.part_number}, Stock: {sp.in_stock_qty}, Category: {sp.category})"
            for sp in spare_parts
        ]) or "No spare parts listed."

        guides_block = "\n\n".join([
            f"[{g.fault_code}] {g.title} (Severity: {g.severity})\n"
            f"Symptom: {g.symptom}\n"
            f"Causes: {'; '.join(g.root_causes or [])}\n"
            f"Steps: {' -> '.join(g.inspection_steps or [])}\n"
            f"Safety: {' | '.join(g.safety_precautions or [])}\n"
            f"Doc Ref: {g.source_doc_reference}"
            for g in matched_guides
        ]) or "None."

        maint_block = "\n".join([
            f"- [{r.date_performed.strftime('%Y-%m-%d')}] {r.fault_title}: {r.action_taken} (Parts: {r.replaced_parts}, Tech: {r.technician_name})"
            for r in maint_records
        ]) or "No prior maintenance logs."

        hist_block = "\n".join([f"{h['role'].upper()}: {h['content']}" for h in history[-4:]]) or "New conversation."

        return f"""You are MECHASTRA, an industrial machine maintenance & safety AI engineer.
{lang_instruction}

SELECTED MACHINE PROFILE:
- Name: {machine.name} (ID: {machine.id})
- Manufacturer / Model: {machine.manufacturer} {machine.model_number}
- Category: {machine.category} | Location: {machine.location_bay}
- Specifications: {json.dumps(machine.specifications)}
- Operating Limits: {json.dumps(machine.operating_limits)}
- Components: {json.dumps([{"name": c.name, "part_number": c.part_number, "status": c.status} for c in machine.components])}

RETRIEVED CURRENT APPROVED MANUALS:
{chunks_block}

REGISTERED FAULT & TROUBLESHOOTING RECORDS:
{guides_block}

SPARE PARTS INVENTORY:
{spares_block}

RECENT MAINTENANCE HISTORY:
{maint_block}

KNOWLEDGE GRAPH LINKS:
{json.dumps(kg_diagnostics)}

RECENT CONVERSATION HISTORY:
{hist_block}

TECHNICIAN QUESTION (Image Attached: {has_image}):
"{question}"

SAFETY & GROUNDING RULES:
1. Rely strictly on the machine profile, uploaded manuals, fault records, and maintenance history above (plus visual observation of the attached image if present).
2. If insufficient information is available in the documentation, set "is_grounded": false and explain what documentation is missing rather than fabricating numbers or procedures.
3. Never instruct an unqualified technician to perform hazardous high-voltage or high-pressure internal repairs without electrical isolation, Lockout/Tagout (LOTO), PPE, and qualified personnel sign-off.
4. Return ONLY valid raw JSON matching this exact schema:
{{
  "is_grounded": true,
  "answer": "Concise executive summary of the diagnosis",
  "problem_understanding": "Clear explanation of what the reported symptom or image shows",
  "possible_causes": ["Cause 1 grounded in documentation", "Cause 2"],
  "initial_inspection": ["Safe visual/sensor check 1", "Check 2"],
  "troubleshooting_procedure": ["1. Step 1 (LOTO first)", "2. Step 2"],
  "required_spare_parts": ["Part Name (PART-NO)"],
  "reference_documents": [
    {{
      "document_id": "DOC-ID",
      "document_title": "Manual Title (Version)",
      "page_number": 1,
      "section_header": "Section Title",
      "excerpt": "Relevant manual excerpt"
    }}
  ],
  "safety_precautions": ["Mandatory LOTO / Isolation / Qualified Personnel rule"]
}}"""

    def _call_openai(self, prompt: str, image_base64: Optional[str]) -> Optional[Dict[str, Any]]:
        try:
            from openai import OpenAI
            client = OpenAI(api_key=settings.OPENAI_API_KEY)
            content: Any = prompt
            if image_base64:
                content = [
                    {"type": "text", "text": prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/jpeg;base64,{image_base64}"}}
                ]
            resp = client.chat.completions.create(
                model=settings.OPENAI_MODEL,
                messages=[{"role": "user", "content": content}],
                response_format={"type": "json_object"},
                temperature=0.15,
                timeout=25
            )
            raw = resp.choices[0].message.content or ""
            return self._normalize_llm_json(raw)
        except Exception:
            return None

    def _call_gemini(self, prompt: str, image_base64: Optional[str]) -> Optional[Dict[str, Any]]:
        models = [settings.LLM_MODEL, "gemini-2.5-flash", "gemini-2.0-flash"]
        parts: List[Dict[str, Any]] = [{"text": prompt}]
        if image_base64:
            parts.append({"inline_data": {"mime_type": "image/jpeg", "data": image_base64}})

        for m in dict.fromkeys(models):
            try:
                url = f"https://generativelanguage.googleapis.com/v1beta/models/{m}:generateContent?key={settings.GEMINI_API_KEY}"
                resp = requests.post(
                    url,
                    json={
                        "contents": [{"parts": parts}],
                        "generationConfig": {"temperature": 0.15, "responseMimeType": "application/json"}
                    },
                    timeout=20
                )
                if resp.status_code == 200:
                    cands = resp.json().get("candidates", [])
                    if cands:
                        raw = cands[0].get("content", {}).get("parts", [{}])[0].get("text", "")
                        parsed = self._normalize_llm_json(raw)
                        if parsed:
                            return parsed
            except Exception:
                continue
        return None

    def _normalize_llm_json(self, raw: str) -> Optional[Dict[str, Any]]:
        match = re.search(r'\{.*\}', raw, re.DOTALL)
        if not match:
            return None
        try:
            data = json.loads(match.group(0))
            return {
                "is_grounded": data.get("is_grounded", True),
                "answer": data.get("answer") or data.get("problem_understanding", ""),
                "problem_understanding": data.get("problem_understanding", ""),
                "possible_causes": data.get("possible_causes", []),
                "initial_inspection": data.get("initial_inspection", []),
                "troubleshooting_procedure": data.get("troubleshooting_procedure", data.get("steps", [])),
                "required_spare_parts": data.get("required_spare_parts", []),
                "citations": data.get("reference_documents", []),
                "safety_precautions": data.get("safety_precautions", [])
            }
        except Exception:
            return None

    def _synthesize_from_db_records(
        self,
        machine: Machine,
        question: str,
        language: str,
        top_chunks: List[DocumentChunk],
        doc_map: Dict[str, Document],
        matched_guides: List[TroubleshootingGuide],
        spare_parts: List[SparePart],
        maint_records: List[MaintenanceRecord],
        has_image: bool
    ) -> Dict[str, Any]:
        primary_guide = matched_guides[0] if matched_guides else None
        primary_chunk = top_chunks[0] if top_chunks else None

        doc_title = (
            f"{doc_map[primary_chunk.document_id].title} (Page {primary_chunk.page_number})"
            if primary_chunk and primary_chunk.document_id in doc_map
            else f"{machine.name} Service Records"
        )

        vision_note = (
            " [Fault photo received; enable OPENAI_API_KEY or GEMINI_API_KEY on backend .env for automated visual pixel inspection — showing retrieved manual guidance below.]"
            if has_image else ""
        )

        problem_understanding = (
            f"Diagnostic assessment for {machine.name} ({machine.id}, Model: {machine.model_number}) "
            f"addressing '{question}', grounded in {doc_title}.{vision_note}"
        )

        if primary_guide:
            possible_causes = list(primary_guide.root_causes or [])
            steps = list(primary_guide.inspection_steps or [])
            safety = list(primary_guide.safety_precautions or [])
            spares = list(primary_guide.required_spares or [])
        else:
            possible_causes = [
                c.content[:140] for c in top_chunks[:2]
            ] or ["Refer to OEM specifications and inspection log."]
            steps = [
                f"Review retrieved section [{c.section_header}, Page {c.page_number}]: {c.content[:180]}"
                for c in top_chunks[:3]
            ]
            safety = []
            spares = [f"{sp.name} ({sp.part_number})" for sp in spare_parts[:3]]

        if not spares and spare_parts:
            spares = [f"{sp.name} ({sp.part_number}) - Stock: {sp.in_stock_qty}" for sp in spare_parts[:3]]

        if not safety:
            safety = [
                "Apply Lockout/Tagout (LOTO) and electrically/hydraulically isolate equipment before opening access guards.",
                "Wear mandatory PPE (safety glasses, insulated/heat-resistant gloves, steel-toe footwear).",
                "Hazardous internal electrical, VFD, or high-pressure repairs must only be performed by qualified maintenance personnel."
            ]

        initial_inspection = [
            f"Confirm machine ID ({machine.id}) and verify nominal operating limits: "
            + ", ".join([f"{k}={v}" for k, v in list((machine.operating_limits or {}).items())[:3]]),
            "Verify recent fault history and check gauges, coolant/oil levels, and abnormal noise before energizing."
        ]

        if maint_records:
            latest = maint_records[0]
            initial_inspection.append(
                f"Recent Maintenance ({latest.date_performed.strftime('%Y-%m-%d')}): {latest.fault_title} - {latest.action_taken[:100]}"
            )

        summary_excerpt = primary_chunk.content[:240] if primary_chunk else (primary_guide.symptom if primary_guide else "")
        answer = (
            f"Based on verified records for {machine.name} ({machine.model_number}): "
            f"{summary_excerpt}"
        )

        if language != "en":
            answer = multilingual_service.translate_industrial_guidance(answer, language)
            problem_understanding = multilingual_service.translate_industrial_guidance(problem_understanding, language)
            possible_causes = [multilingual_service.translate_industrial_guidance(c, language) for c in possible_causes]
            initial_inspection = [multilingual_service.translate_industrial_guidance(i, language) for i in initial_inspection]
            steps = [multilingual_service.translate_industrial_guidance(s, language) for s in steps]
            safety = [multilingual_service.translate_industrial_guidance(w, language) for w in safety]

        return {
            "is_grounded": True,
            "answer": answer,
            "problem_understanding": problem_understanding,
            "possible_causes": possible_causes,
            "initial_inspection": initial_inspection,
            "troubleshooting_procedure": steps,
            "required_spare_parts": spares,
            "safety_precautions": safety
        }


rag_engine = RagEngine()
