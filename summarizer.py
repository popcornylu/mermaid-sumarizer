#!/usr/bin/env python3
"""
Mermaid DAG Summarizer - Clean Implementation
Simplified to core functionality: parse, add attributes, output
"""

import re
from collections import defaultdict
from dataclasses import dataclass
from typing import Dict, Set, Tuple


@dataclass
class Node:
    """Represents a node in the DAG"""
    idx: int  # Unique index for the node
    id: str
    label: str
    change_status: str = None  # "added", "removed", "modified", or None
    impacted: bool = False
    is_root: bool = False  # True if node has no parents
    is_leaf: bool = False  # True if node has no children
    merged_node_indices: list[int] = None  # Indices of nodes merged into this node


class Summarizer:
    """Simple Mermaid DAG Summarizer"""

    def __init__(self):
        self.nodes: Dict[int, Node] = {}  # Maps node idx -> Node
        self.node_id_to_idx: Dict[str, int] = {}  # Maps node id -> idx (for lookup during parsing)
        self.edges: list[Tuple[int, int]] = []  # (from_idx, to_idx)
        self.parent_map: Dict[int, list[int]] = {}  # Maps child_idx -> [parent_idx, ...]
        self.child_map: Dict[int, list[int]] = {}   # Maps parent_idx -> [child_idx, ...]
        self.next_idx = 0  # Counter for assigning indices
        self.roots: list[int] = []  # List of root node indices (nodes with no parents)
        self.modified_nodes: list[int] = []  # List of all modified node indices

    def normalize_label(self, label: str) -> Tuple[str, bool]:
        """Normalize a node label by removing extra text and detecting if it contains 'What's Changed'.

        Returns:
            Tuple of (normalized_label, is_modified)
        """
        # Check if label contains "What's Changed" or similar pattern before normalization
        is_modified = "what" in label.lower() and "change" in label.lower()

        # Remove any text from "What" onwards (where the change indicator starts)
        if "What" in label or "[what" in label.lower():
            # Find where "What" appears (case-insensitive)
            label_lower = label.lower()
            what_idx = label_lower.find("what")
            if what_idx >= 0:
                label = label[:what_idx]

        # Clean up the label: remove newlines, extra whitespace, and trailing punctuation
        normalized = label.strip()
        # Remove any trailing brackets or special characters
        normalized = re.sub(r'[\s\[\]\n]+$', '', normalized)

        return normalized, is_modified

    def parse_mermaid(self, filepath: str) -> None:
        """Step 1: Parse Mermaid diagram and extract nodes and edges"""
        with open(filepath, 'r') as f:
            content = f.read()

        # Parse node declarations: id["label"] - using DOTALL flag to match across newlines
        node_pattern = r'(\w+(?:\.\w+)*)\["(.*?)"\]'
        for match in re.finditer(node_pattern, content, re.DOTALL):
            node_id = match.group(1)
            label = match.group(2)
            # Skip if already processed
            if node_id in self.node_id_to_idx:
                continue
            # Normalize label and detect if modified
            normalized_label, is_modified = self.normalize_label(label)
            # Assign index
            idx = self.next_idx
            self.next_idx += 1
            # Create node
            node = Node(idx=idx, id=node_id, label=normalized_label)
            # Set change_status during parsing if "What's Changed" is detected
            if is_modified:
                node.change_status = "modified"
            self.nodes[idx] = node
            self.node_id_to_idx[node_id] = idx

        # Parse edges: id-->id
        edge_pattern = r'(\w+(?:\.\w+)*)--+>(\w+(?:\.\w+)*)'
        for match in re.finditer(edge_pattern, content):
            parent_id = match.group(1)
            child_id = match.group(2)
            # Create nodes if they don't exist
            if parent_id not in self.node_id_to_idx:
                idx = self.next_idx
                self.next_idx += 1
                node = Node(idx=idx, id=parent_id, label=parent_id)
                self.nodes[idx] = node
                self.node_id_to_idx[parent_id] = idx
            if child_id not in self.node_id_to_idx:
                idx = self.next_idx
                self.next_idx += 1
                node = Node(idx=idx, id=child_id, label=child_id)
                self.nodes[idx] = node
                self.node_id_to_idx[child_id] = idx
            # Add edge with indices
            parent_idx = self.node_id_to_idx[parent_id]
            child_idx = self.node_id_to_idx[child_id]
            self.edges.append((parent_idx, child_idx))

        # Build parent_map and child_map
        for idx in self.nodes.keys():
            self.parent_map[idx] = []
            self.child_map[idx] = []

        for parent_idx, child_idx in self.edges:
            self.child_map[parent_idx].append(child_idx)
            self.parent_map[child_idx].append(parent_idx)

        print(f"Parsed: {len(self.nodes)} nodes, {len(self.edges)} edges")

    def add_node_attributes(self) -> None:
        """Step 2: Add attributes to nodes

        The change_status is already set during parsing if "What's Changed" is detected.
        This method sets is_root and is_leaf attributes based on the graph structure,
        and marks all downstream nodes as impacted.
        """
        # Determine root, leaf, and modified nodes based on parent_map and child_map
        self.roots = []
        self.modified_nodes = []
        for idx, node in self.nodes.items():
            # A node is a root if it has no parents
            if len(self.parent_map.get(idx, [])) == 0:
                node.is_root = True
                self.roots.append(idx)
            else:
                node.is_root = False

            # A node is a leaf if it has no children
            if len(self.child_map.get(idx, [])) == 0:
                node.is_leaf = True
            else:
                node.is_leaf = False

            # Collect all modified nodes
            if node.change_status == "modified":
                self.modified_nodes.append(idx)

        # Mark all downstream nodes of modified nodes as impacted
        impacted_indices = self.get_all_downstream_nodes(self.modified_nodes)
        for idx in impacted_indices:
            self.nodes[idx].impacted = True

    def merge_nodes(self) -> None:
        """Step 2.5: Merge nodes for cleaner summary using iterative BFS.

        Traverse from all roots using a queue (BFS):
        - If node is modified, continue to next
        - Collect candidate children to merge:
          - If child is modified, continue to next
          - If child has more than one parent, continue to next
          - Add to candidate list
        - If candidates > 1, merge them into one node
        """
        # Build new structures with only remaining nodes
        new_nodes = {}
        new_parent_map = {}

        queue = list(self.roots)
        visited = set()

        while queue:
            node_idx = queue.pop(0)  # BFS: pop from front (FIFO)

            if node_idx in visited:
                continue

            visited.add(node_idx)
            node = self.nodes[node_idx]

            # Add this node to new structures
            if node_idx not in new_nodes:
                new_nodes[node_idx] = node
                new_parent_map[node_idx] = list(self.parent_map.get(node_idx, []))

            # Skip if this node is modified
            if node.change_status == "modified":
                # Still add children to queue
                for child_idx in self.child_map.get(node_idx, []):
                    if child_idx not in visited and child_idx not in new_nodes:
                        queue.append(child_idx)
                continue

            # Step 1: List candidates
            candidates = []

            for child_idx in self.child_map.get(node_idx, []):
                if child_idx in visited:
                    continue

                child = self.nodes[child_idx]
                label = child.label

                # Skip if child is modified - add to queue for later processing
                if child.change_status == "modified":
                    if child_idx not in new_nodes:
                        queue.append(child_idx)
                    continue

                # Skip if child has more than one parent - add to queue for later processing
                if len(self.parent_map.get(child_idx, [])) > 1:
                    if child_idx not in new_nodes:
                        queue.append(child_idx)
                    continue

                candidates.append(child_idx)

            # Step 2: Merge if more than one candidate
            if len(candidates) > 1:
                merged_idx = candidates[0]
                merged_node = self.nodes[merged_idx]

                # Collect all children from all candidates
                all_children = set()
                all_merged_indices = [merged_idx]

                for candidate_idx in candidates:
                    all_children.update(self.child_map.get(candidate_idx, []))
                    if candidate_idx != merged_idx:
                        all_merged_indices.append(candidate_idx)

                # Update the merged node
                merged_node.merged_node_indices = all_merged_indices
                merged_node.label = f"[{len(all_merged_indices)} nodes]"

                # Update parent_map and child_map in place
                # For each child of candidates, update its parent references
                for child_idx in all_children:
                    if child_idx in self.parent_map:
                        new_parents = []
                        for p_idx in self.parent_map[child_idx]:
                            if p_idx in all_merged_indices:
                                if merged_idx not in new_parents:
                                    new_parents.append(merged_idx)
                            else:
                                new_parents.append(p_idx)
                        self.parent_map[child_idx] = new_parents

                # Update merged node's children to be union of all candidates' children
                self.child_map[merged_idx] = list(all_children)

                # Update parent node's children to replace candidates with merged_idx
                if node_idx in self.child_map:
                    new_children = []
                    for c_idx in self.child_map[node_idx]:
                        if c_idx in all_merged_indices:
                            if merged_idx not in new_children:
                                new_children.append(merged_idx)
                        else:
                            new_children.append(c_idx)
                    self.child_map[node_idx] = new_children

                # Add merged node to new structures
                if merged_idx not in new_nodes:
                    new_nodes[merged_idx] = merged_node
                    new_parent_map[merged_idx] = list(self.parent_map.get(merged_idx, []))

                # Add merged node to queue for processing (next layer)
                queue.append(merged_idx)
            else:
                # Add candidate children to queue for processing
                for child_idx in candidates:
                    if child_idx not in visited and child_idx not in new_nodes:
                        queue.append(child_idx)

        # Build new_edges and new_child_map from new_parent_map
        new_edges = []
        new_child_map = {}
        for idx in new_nodes.keys():
            new_child_map[idx] = []

        # Filter new_parent_map to only include parents that exist in new_nodes
        for child_idx in list(new_parent_map.keys()):
            new_parent_map[child_idx] = [p for p in new_parent_map[child_idx] if p in new_nodes]

        for child_idx, parents in new_parent_map.items():
            for parent_idx in parents:
                new_edges.append((parent_idx, child_idx))
                new_child_map[parent_idx].append(child_idx)

        # Calculate merged nodes count
        merged_count = sum(1 for node in new_nodes.values() if node.merged_node_indices)

        # Reassign to self
        self.nodes = new_nodes
        self.edges = new_edges
        self.parent_map = new_parent_map
        self.child_map = new_child_map

        print(f"Merged nodes: {len(self.nodes) - merged_count} nodes removed (into {merged_count} merged nodes)")

    def get_all_downstream_nodes(self, start_node_indices: list[int]) -> list[int]:
        """Find all downstream nodes using BFS (breadth-first search).

        Args:
            start_node_indices: List of starting node indices

        Returns:
            List of all downstream node indices (including start nodes)
        """
        visited = set()
        queue = list(start_node_indices)

        while queue:
            current_idx = queue.pop(0)

            if current_idx in visited:
                continue

            visited.add(current_idx)

            # Add all children (downstream nodes) to the queue
            children = self.child_map.get(current_idx, [])
            for child_idx in children:
                if child_idx not in visited:
                    queue.append(child_idx)

        return list(visited)

    def get_style_class(self, node: Node) -> str:
        """Get the style class name for a node"""
        # Check if this is a merged node (pink background)
        if node.merged_node_indices:
            return "merged"
        elif node.change_status == "added":
            return "added"
        elif node.change_status == "removed":
            return "removed"
        elif node.change_status == "modified":
            return "modified"
        elif node.impacted:
            return "impacted"
        else:  # unchanged (no change_status and not impacted)
            return "unchanged"

    def output_mermaid(self, output_file: str = "output.mmd") -> None:
        """Step 3: Output the graph as a Mermaid diagram with styling"""
        # Count stats
        modified_count = sum(1 for n in self.nodes.values() if n.change_status == "modified")
        impacted_count = sum(1 for n in self.nodes.values() if n.impacted)
        total_count = len(self.nodes)

        # Create mapping for display IDs - all nodes use node_X format based on their index
        # Nodes are already indexed, so we create display IDs based on sorted indices
        idx_to_display = {}
        for display_index, idx in enumerate(sorted(self.nodes.keys())):
            idx_to_display[idx] = f"node_{display_index}"

        # Define the style classes (matching example format)
        style_defs = {
            "added": "fill:#d4edda,stroke:#28a745,color:#000",
            "removed": "fill:#f8d7da,stroke:#dc3545,color:#000",
            "modified": "fill:#fff3cd,stroke:#ffc107,color:#000",
            "merged": "fill:#ffc0cb,stroke:#ff69b4,color:#000",
            "impacted": "fill:#ffffff,stroke:#ffc107,color:#000",
            "unchanged": "fill:#ffffff,stroke:#d3d3d3,color:#999"
        }

        # Build mermaid output
        output_lines = []
        output_lines.append("graph LR")

        # Add all node declarations with style classes using ::: syntax
        for idx in sorted(self.nodes.keys()):
            node = self.nodes[idx]
            display_id = idx_to_display[idx]
            style_class = self.get_style_class(node)
            # Format: nodeid["label"]:::classname
            output_lines.append(f'    {display_id}["{node.label}"]:::{style_class}')

        # Add edges (only for nodes that still exist)
        for parent_idx, child_idx in self.edges:
            if parent_idx in idx_to_display and child_idx in idx_to_display:
                parent_display = idx_to_display[parent_idx]
                child_display = idx_to_display[child_idx]
                output_lines.append(f"    {parent_display} --> {child_display}")

        # Add style class definitions at the end
        for style_name, style_def in style_defs.items():
            output_lines.append(f"    classDef {style_name} {style_def}")

        # Write to file
        with open(output_file, 'w') as f:
            f.write('\n'.join(output_lines))

        print(f"Output written to {output_file}")


def main():
    """Main entry point"""
    summarizer = Summarizer()

    # Step 1: Parse
    print("Step 1: Parsing mermaid diagram...")
    summarizer.parse_mermaid("diagram.mmd")

    # Step 2: Add attributes
    print("Step 2: Adding node attributes...")
    summarizer.add_node_attributes()

    # Step 2.5: Merge nodes
    print("Step 2.5: Merging nodes...")
    summarizer.merge_nodes()

    # Step 3: Output
    print("Step 3: Generating output...")
    summarizer.output_mermaid("output.mmd")

    print("\nDone!")


if __name__ == "__main__":
    main()
