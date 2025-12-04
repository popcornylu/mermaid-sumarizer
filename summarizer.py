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
    id: str
    label: str
    change_status: str = None  # "added", "removed", "modified", or None
    impacted: bool = False


class Summarizer:
    """Simple Mermaid DAG Summarizer"""

    def __init__(self):
        self.nodes: Dict[str, Node] = {}
        self.edges: list[Tuple[str, str]] = []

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
            # Normalize label and detect if modified
            normalized_label, is_modified = self.normalize_label(label)
            node = Node(id=node_id, label=normalized_label)
            # Set change_status during parsing if "What's Changed" is detected
            if is_modified:
                node.change_status = "modified"
            self.nodes[node_id] = node

        # Parse edges: id-->id
        edge_pattern = r'(\w+(?:\.\w+)*)--+>(\w+(?:\.\w+)*)'
        for match in re.finditer(edge_pattern, content):
            parent = match.group(1)
            child = match.group(2)
            # Create nodes if they don't exist
            if parent not in self.nodes:
                self.nodes[parent] = Node(id=parent, label=parent)
            if child not in self.nodes:
                self.nodes[child] = Node(id=child, label=child)
            self.edges.append((parent, child))

        print(f"Parsed: {len(self.nodes)} nodes, {len(self.edges)} edges")

    def add_node_attributes(self) -> None:
        """Step 2: Add attributes to nodes

        The change_status is already set during parsing if "What's Changed" is detected.
        This method can be extended in the future to add more attributes like impacted status.
        """
        # Ensure nodes without explicit change_status are set to None
        for node_id, node in self.nodes.items():
            if node.change_status is None:
                node.change_status = None

    def get_style_class(self, node: Node) -> str:
        """Get the style class name for a node"""
        if node.change_status == "added":
            return "added"
        elif node.change_status == "removed":
            return "removed"
        elif node.change_status == "modified":
            return "modified"
        elif node.impacted:
            return "impacted"
        else:  # unchanged (no change_status and not impacted)
            return "unchanged"

    def output_markdown(self, output_file: str = "output.md") -> None:
        """Step 3: Output the graph with mermaid styling"""
        # Count stats
        modified_count = sum(1 for n in self.nodes.values() if n.change_status == "modified")
        impacted_count = sum(1 for n in self.nodes.values() if n.impacted)
        total_count = len(self.nodes)

        # Create mapping for short IDs (use last part of dot-separated names)
        def short_id(node_id: str) -> str:
            return node_id.split('.')[-1] if '.' in node_id else node_id

        # Define the style classes (matching example format)
        style_defs = {
            "added": "fill:#d4edda,stroke:#28a745,color:#000",
            "removed": "fill:#f8d7da,stroke:#dc3545,color:#000",
            "modified": "fill:#fff3cd,stroke:#ffc107,color:#000",
            "impacted": "fill:#ffffff,stroke:#ffc107,color:#000",
            "unchanged": "fill:#ffffff,stroke:#d3d3d3,color:#999"
        }

        # Build markdown output
        output_lines = []
        output_lines.append("---")
        output_lines.append("### Summary")
        output_lines.append(f"Modified = {modified_count} nodes")
        output_lines.append(f"Impacted = {impacted_count} nodes")
        output_lines.append(f"Total = {total_count} nodes")
        output_lines.append("")
        output_lines.append("### Impact Radius")
        output_lines.append("```mermaid")
        output_lines.append("graph LR")

        # Add all node declarations with style classes using ::: syntax
        for node_id in sorted(self.nodes.keys()):
            node = self.nodes[node_id]
            short_name = short_id(node_id)
            style_class = self.get_style_class(node)
            # Format: nodeid["label<br/>(type)"]:::classname
            output_lines.append(f'    {short_name}["{node.label}"]:::{style_class}')

        output_lines.append("")

        # Add edges
        for parent_id, child_id in self.edges:
            parent_short = short_id(parent_id)
            child_short = short_id(child_id)
            output_lines.append(f"    {parent_short} --> {child_short}")

        output_lines.append("")

        # Add style class definitions at the end
        for style_name, style_def in style_defs.items():
            output_lines.append(f"    classDef {style_name} {style_def}")

        output_lines.append("```")
        output_lines.append("---")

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

    # Step 3: Output
    print("Step 3: Generating output...")
    summarizer.output_markdown("output.md")

    print("\nDone!")


if __name__ == "__main__":
    main()
