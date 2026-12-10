import os
import uuid
import re
from typing import List, Tuple
from pypdf import PdfReader
from app.services.embedding_service import embedding_service
from app.db.models import DocumentChunk

class DocumentProcessor:
    def __init__(self, word_chunk_size: int = 120, word_overlap: int = 25):
        self.word_chunk_size = word_chunk_size
        self.word_overlap = word_overlap

    def extract_pdf_pages(self, file_path: str) -> Tuple[int, List[Tuple[int, str]]]:
        """
        Extracts readable text per page from a PDF using pypdf.
        Falls back cleanly for scanned pages via pytesseract OCR if available on host.
        Returns (total_page_count, [(page_number, page_text), ...]).
        """
        reader = PdfReader(file_path)
        total_pages = len(reader.pages)
        pages_text: List[Tuple[int, str]] = []

        for idx, page in enumerate(reader.pages, start=1):
            raw_text = (page.extract_text() or "").strip()
            if len(raw_text) < 20:
                # Try OCR if images are present and pytesseract is available
                ocr_text = self._try_ocr_page(page)
                if ocr_text:
                    raw_text = ocr_text
            if raw_text:
                pages_text.append((idx, raw_text))

        return max(total_pages, 1), pages_text

    def _try_ocr_page(self, page) -> str:
        try:
            import pytesseract
            from PIL import Image
            import io
            texts = []
            for image_file_obj in getattr(page, "images", []):
                img = Image.open(io.BytesIO(image_file_obj.data))
                texts.append(pytesseract.image_to_string(img))
            return "\n".join(texts).strip()
        except Exception:
            return ""

    def process_file_into_chunks(
        self,
        document_id: str,
        machine_id: str,
        file_path: str,
        title: str,
        fallback_text: str = ""
    ) -> Tuple[int, List[DocumentChunk]]:
        """
        Processes PDF, text, or image attachments into page-preserving DocumentChunk rows.
        """
        ext = os.path.splitext(file_path)[1].lower()
        all_chunks: List[DocumentChunk] = []
        page_count = 1

        if ext == ".pdf" and os.path.exists(file_path):
            try:
                page_count, pages = self.extract_pdf_pages(file_path)
                for p_no, p_text in pages:
                    all_chunks.extend(
                        self.process_text_into_chunks(
                            document_id=document_id,
                            machine_id=machine_id,
                            text_content=p_text,
                            page_number=p_no,
                            section_header=f"{title} - Page {p_no}"
                        )
                    )
            except Exception:
                pass
        elif ext in (".txt", ".md", ".csv", ".json") and os.path.exists(file_path):
            try:
                with open(file_path, "r", encoding="utf-8", errors="ignore") as f:
                    txt = f.read()
                all_chunks.extend(
                    self.process_text_into_chunks(
                        document_id=document_id,
                        machine_id=machine_id,
                        text_content=txt,
                        page_number=1,
                        section_header=title
                    )
                )
            except Exception:
                pass

        if not all_chunks and fallback_text:
            all_chunks.extend(
                self.process_text_into_chunks(
                    document_id=document_id,
                    machine_id=machine_id,
                    text_content=fallback_text,
                    page_number=1,
                    section_header=title
                )
            )

        return page_count, all_chunks

    def process_text_into_chunks(
        self,
        document_id: str,
        machine_id: str,
        text_content: str,
        page_number: int = 1,
        section_header: str = "General"
    ) -> List[DocumentChunk]:
        normalized_text = re.sub(r'\s+', ' ', text_content).strip()
        if not normalized_text:
            return []

        chunks: List[DocumentChunk] = []
        words = normalized_text.split()
        total_words = len(words)

        start_idx = 0
        while start_idx < total_words:
            end_idx = min(start_idx + self.word_chunk_size, total_words)
            chunk_str = " ".join(words[start_idx:end_idx])

            header_match = re.search(
                r'(Section\s+\d+(?:\.\d+)?[:\s-]*[A-Za-z0-9\s,&/-]{0,40}|CHAPTER\s+\d+[:\s-]*[A-Za-z0-9\s]{0,30}|WARNING:|SAFETY:|ERROR\s+[A-Z0-9-]+)',
                chunk_str,
                re.IGNORECASE
            )
            detected_header = header_match.group(0).strip() if header_match else section_header

            vec = embedding_service.get_embedding(chunk_str)
            chunk = DocumentChunk(
                id=f"chk_{uuid.uuid4().hex[:12]}",
                document_id=document_id,
                machine_id=machine_id,
                page_number=page_number,
                section_header=detected_header[:250],
                content=chunk_str,
                embedding=vec,
                chunk_metadata={
                    "word_count": end_idx - start_idx,
                    "start_word": start_idx,
                    "end_word": end_idx
                }
            )
            chunks.append(chunk)

            if end_idx == total_words:
                break
            start_idx += (self.word_chunk_size - self.word_overlap)

        return chunks

document_processor = DocumentProcessor()
