from typing import Dict, List, Any, Optional

class KnowledgeGraphNode:
    def __init__(self, node_id: str, label: str, node_type: str, properties: Dict[str, Any] = None):
        self.node_id = node_id
        self.label = label
        self.node_type = node_type # Machine, Component, Fault, Symptom, SparePart, Document, SafetyRule
        self.properties = properties or {}

class KnowledgeGraphEdge:
    def __init__(self, source_id: str, target_id: str, relation: str, properties: Dict[str, Any] = None):
        self.source_id = source_id
        self.target_id = target_id
        self.relation = relation # HAS_COMPONENT, REQUIRES_PART, EXHIBITS_FAULT, CAUSES_SYMPTOM, DOCUMENTED_IN, REQUIRES_SAFETY
        self.properties = properties or {}

class MachineKnowledgeGraph:
    def __init__(self):
        self.nodes: Dict[str, KnowledgeGraphNode] = {}
        self.edges: List[KnowledgeGraphEdge] = []
        self._adjacency: Dict[str, List[KnowledgeGraphEdge]] = {}
        self._reverse_adjacency: Dict[str, List[KnowledgeGraphEdge]] = {}

    def add_node(self, node_id: str, label: str, node_type: str, properties: Dict[str, Any] = None):
        node = KnowledgeGraphNode(node_id, label, node_type, properties)
        self.nodes[node_id] = node
        if node_id not in self._adjacency:
            self._adjacency[node_id] = []
        if node_id not in self._reverse_adjacency:
            self._reverse_adjacency[node_id] = []
        return node

    def add_edge(self, source_id: str, target_id: str, relation: str, properties: Dict[str, Any] = None):
        edge = KnowledgeGraphEdge(source_id, target_id, relation, properties)
        self.edges.append(edge)
        self._adjacency.setdefault(source_id, []).append(edge)
        self._reverse_adjacency.setdefault(target_id, []).append(edge)
        return edge

    def get_machine_subgraph(self, machine_id: str) -> Dict[str, Any]:
        """
        Traverses all nodes linked to the machine up to 3 hops away.
        """
        visited_node_ids = set()
        queue = [machine_id]
        visited_node_ids.add(machine_id)

        subgraph_nodes = []
        subgraph_edges = []

        while queue:
            current_id = queue.pop(0)
            if current_id in self.nodes:
                subgraph_nodes.append({
                    "id": current_id,
                    "label": self.nodes[current_id].label,
                    "type": self.nodes[current_id].node_type,
                    "properties": self.nodes[current_id].properties
                })

            for edge in self._adjacency.get(current_id, []):
                subgraph_edges.append({
                    "source": edge.source_id,
                    "target": edge.target_id,
                    "relation": edge.relation
                })
                if edge.target_id not in visited_node_ids:
                    visited_node_ids.add(edge.target_id)
                    queue.append(edge.target_id)

        return {"nodes": subgraph_nodes, "edges": subgraph_edges}

    def query_diagnostics(self, machine_id: str, query_text: str) -> Dict[str, Any]:
        """
        Searches graph for matching components, symptoms, faults, and associated safety rules.
        """
        query_lower = query_text.lower()
        matched_components = []
        matched_faults = []
        matched_spares = []
        matched_safety = []

        # Find directly linked nodes
        for edge in self._adjacency.get(machine_id, []):
            target = self.nodes.get(edge.target_id)
            if not target:
                continue

            if target.node_type == "Component":
                # Check if component mentioned or relevant
                comp_name = target.label.lower()
                if comp_name in query_lower or any(word in query_lower for word in comp_name.split() if len(word) > 3):
                    matched_components.append(target)

            # Traverse child faults
            for comp_edge in self._adjacency.get(target.node_id, []):
                child = self.nodes.get(comp_edge.target_id)
                if not child:
                    continue

                if child.node_type == "Fault":
                    fault_text = f"{child.label} {child.properties.get('symptom', '')}".lower()
                    if any(term in query_lower for term in fault_text.split() if len(term) > 3):
                        matched_faults.append(child)
                        # Check safety & spares linked to fault
                        for fault_edge in self._adjacency.get(child.node_id, []):
                            fault_child = self.nodes.get(fault_edge.target_id)
                            if fault_child:
                                if fault_child.node_type == "SafetyRule":
                                    matched_safety.append(fault_child.label)
                                elif fault_child.node_type == "SparePart":
                                    matched_spares.append(fault_child.label)

        return {
            "components": [c.label for c in matched_components],
            "faults": [{"name": f.label, "details": f.properties} for f in matched_faults],
            "spares": list(set(matched_spares)),
            "safety_rules": list(set(matched_safety))
        }

knowledge_graph = MachineKnowledgeGraph()

