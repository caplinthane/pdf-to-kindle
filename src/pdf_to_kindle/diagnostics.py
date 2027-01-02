# Licensed under GNU AGPL-3.0-only. See LICENSE.
"""Layout helpers for inspecting extracted PDF pages."""


def group_visual_rows(page_blocks, vertical_tolerance=3.0):
    """Group extracted text fragments into rows and sort each row left to right."""
    page_lines = []
    for block in page_blocks:
        for line in block["line_details"]:
            x0, y0, x1, y1 = line["bbox"]
            page_lines.append(
                {
                    "text": line["text"],
                    "bbox": line["bbox"],
                    "x0": x0,
                    "y0": y0,
                    "y1": y1,
                    "y_center": (y0 + y1) / 2,
                }
            )

    page_lines.sort(key=lambda line: line["y_center"])
    visual_rows = []
    for line in page_lines:
        if not visual_rows:
            visual_rows.append([line])
            continue
        current_row = visual_rows[-1]
        row_center = sum(item["y_center"] for item in current_row) / len(current_row)
        if abs(line["y_center"] - row_center) <= vertical_tolerance:
            current_row.append(line)
        else:
            visual_rows.append([line])

    for row in visual_rows:
        row.sort(key=lambda line: line["x0"])
    return visual_rows


def build_page_layout(page_blocks):
    """Build rows with their bounding boxes and fragments for one page."""
    visual_rows = group_visual_rows(page_blocks)
    page_layout = {
        "page": page_blocks[0]["page"] if page_blocks else None,
        "rows": [],
    }
    for row in visual_rows:
        x0 = min(fragment["bbox"][0] for fragment in row)
        y0 = min(fragment["bbox"][1] for fragment in row)
        x1 = max(fragment["bbox"][2] for fragment in row)
        y1 = max(fragment["bbox"][3] for fragment in row)
        row_center = sum(fragment["y_center"] for fragment in row) / len(row)
        page_layout["rows"].append(
            {
                "x0": x0,
                "y_center": row_center,
                "bbox": (x0, y0, x1, y1),
                "fragments": row,
            }
        )
    return page_layout


def analyse_horizontal_layout(page_blocks, page_width):
    """Count fragments and occupied horizontal zones for one page."""
    rows = build_page_layout(page_blocks)["rows"]
    occupied_zones = set()
    multi_zone_rows = 0
    widest_row = 0
    total_fragments = 0
    for row in rows:
        row_zones = set()
        for fragment in row["fragments"]:
            x0, _y0, x1, _y1 = fragment["bbox"]
            centre_x = (x0 + x1) / 2
            if centre_x < page_width / 3:
                zone = "left"
            elif centre_x < page_width * 2 / 3:
                zone = "middle"
            else:
                zone = "right"
            row_zones.add(zone)
            occupied_zones.add(zone)
        if len(row_zones) > 1:
            multi_zone_rows += 1
        widest_row = max(widest_row, len(row["fragments"]))
        total_fragments += len(row["fragments"])
    return {
        "page": page_blocks[0]["page"],
        "row_count": len(rows),
        "fragment_count": total_fragments,
        "occupied_zones": occupied_zones,
        "multi_zone_rows": multi_zone_rows,
        "widest_row": widest_row,
    }
