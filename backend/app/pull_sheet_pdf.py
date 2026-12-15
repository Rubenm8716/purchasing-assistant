from io import BytesIO
from datetime import date, datetime
from zoneinfo import ZoneInfo
from xml.sax.saxutils import escape

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.enums import TA_LEFT, TA_RIGHT
from reportlab.platypus import (
    SimpleDocTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle
)

from reportlab.lib.enums import TA_LEFT, TA_RIGHT, TA_CENTER

from reportlab.graphics.shapes import Drawing, Rect

import logging

from PIL import Image as PILImage, ImageOps
from reportlab.platypus import Image as PDFImage

from app.photo_storage import resolve_inventory_photo_path

from reportlab.platypus import KeepTogether

logger = logging.getLogger(__name__)

# Inventory photograph configuration
PHOTO_WIDTH = 76
PHOTO_HEIGHT = 68
PHOTO_MAX_PIXELS = 400

# Document configuration
PAGE_WIDTH, PAGE_HEIGHT = letter
PAGE_MARGIN = 36
CONTENT_WIDTH = PAGE_WIDTH - (PAGE_MARGIN * 2) - 12

# Document colors
PRIMARY_COLOR = colors.HexColor("#172333")
SECONDARY_COLOR = colors.HexColor("#64748B")
LIGHT_BACKGROUND = colors.HexColor("#F2F4F6")
BORDER_COLOR = colors.HexColor("#DDE2E7")


def safe_text(value) -> str:
    """Prepare database text for ReportLab paragraphs."""
    if value is None:
        return ""

    return escape(str(value))


def format_date(value) -> str:
    """Format a date for display on the document."""
    if not value:
        return "Not specified"

    if isinstance(value, str):
        value = date.fromisoformat(value)

    return value.strftime("%b %d, %Y")


def format_finalized_date(value) -> str:
    """Convert the finalization timestamp to Dallas time."""
    if not value:
        return "Not specified"

    if isinstance(value, str):
        value = datetime.fromisoformat(value)

    local_time = value.astimezone(
        ZoneInfo("America/Chicago")
    )

    return local_time.strftime("%b %d, %Y")


def build_styles() -> dict:
    """Define reusable document text styles."""

    return {
        "title": ParagraphStyle(
            name="DocumentTitle",
            fontName="Helvetica-Bold",
            fontSize=20,
            leading=24,
            textColor=PRIMARY_COLOR,
            alignment=TA_LEFT
        ),

        "subtitle": ParagraphStyle(
            name="DocumentSubtitle",
            fontName="Helvetica",
            fontSize=8,
            leading=12,
            textColor=SECONDARY_COLOR
        ),

        "revision": ParagraphStyle(
            name="Revision",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=15,
            textColor=PRIMARY_COLOR,
            alignment=TA_RIGHT
        ),

        "revision_date": ParagraphStyle(
            name="RevisionDate",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=SECONDARY_COLOR,
            alignment=TA_RIGHT
        ),

        "event_name": ParagraphStyle(
            name="EventName",
            fontName="Helvetica-Bold",
            fontSize=17,
            leading=21,
            textColor=PRIMARY_COLOR
        ),

        "body": ParagraphStyle(
            name="Body",
            fontName="Helvetica",
            fontSize=10,
            leading=14,
            textColor=PRIMARY_COLOR
        ),

        "label": ParagraphStyle(
            name="Label",
            fontName="Helvetica-Bold",
            fontSize=8,
            leading=11,
            textColor=SECONDARY_COLOR
        ),
        "summary_value": ParagraphStyle(
            name="SummaryValue",
            fontName="Helvetica-Bold",
            fontSize=23,
            leading=28,
            textColor=PRIMARY_COLOR
        ),
        "table_header": ParagraphStyle(
            name="TableHeader",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=colors.white
        ),

        "table_header_center": ParagraphStyle(
            name="TableHeaderCenter",
            fontName="Helvetica-Bold",
            fontSize=9,
            leading=12,
            textColor=colors.white,
            alignment=TA_CENTER
        ),

        "item_name": ParagraphStyle(
            name="ItemName",
            fontName="Helvetica-Bold",
            fontSize=11,
            leading=15,
            textColor=PRIMARY_COLOR
        ),

        "item_details": ParagraphStyle(
            name="ItemDetails",
            fontName="Helvetica",
            fontSize=9,
            leading=12,
            textColor=SECONDARY_COLOR
        ),

        "item_notes": ParagraphStyle(
            name="ItemNotes",
            fontName="Helvetica",
            fontSize=9,
            leading=13,
            textColor=PRIMARY_COLOR
        ),

        "item_quantity": ParagraphStyle(
            name="ItemQuantity",
            fontName="Helvetica-Bold",
            fontSize=18,
            leading=22,
            textColor=PRIMARY_COLOR,
            alignment=TA_CENTER
        ),

        "photo_placeholder": ParagraphStyle(
            name="PhotoPlaceholder",
            fontName="Helvetica",
            fontSize=8,
            leading=10,
            textColor=SECONDARY_COLOR,
            alignment=TA_CENTER
        ),
    }

def build_header(pull_sheet: dict, styles: dict) -> Table:
    """Build the document title and revision header."""

    revision = pull_sheet["revision_number"]

    finalized_date = format_finalized_date(
        pull_sheet.get("finalized_at")
    )

    left_content = [
        Paragraph(
            "WAREHOUSE PULL SHEET",
            styles["title"]
        ),
        Paragraph(
            "INTERNAL OPERATIONS",
            styles["subtitle"]
        )
    ]

    right_content = [
        Paragraph(
            f"REVISION {revision:02d}",
            styles["revision"]
        ),
        Paragraph(
            finalized_date,
            styles["revision_date"]
        )
    ]

    header = Table(
        [[left_content, right_content]],
        colWidths=[
            CONTENT_WIDTH * 0.72,
            CONTENT_WIDTH * 0.28
        ]
    )

    header.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 12),
        ("LINEBELOW", (0, 0), (-1, -1), 1.5, PRIMARY_COLOR)
    ]))

    return header

def build_event_details(
    pull_sheet: dict,
    styles: dict
) -> Table:
    """Build the event information section."""

    def detail(label, value):
        return [
            Paragraph(label, styles["label"]),
            Paragraph(
                safe_text(value or "Not specified"),
                styles["body"]
            )
        ]

    event_details = Table(
        [
            [
                detail(
                    "DELIVERY DATE",
                    format_date(pull_sheet.get("delivery_date"))
                ),
                detail(
                    "EVENT DATE",
                    format_date(pull_sheet.get("event_date"))
                ),
                detail(
                    "PICKUP DATE",
                    format_date(pull_sheet.get("pickup_date"))
                )
            ],
            [
                detail(
                    "LOCATION",
                    pull_sheet.get("event_location")
                ),
                "",
                detail(
                    "FINALIZED BY",
                    pull_sheet.get("finalized_by_name")
                )
            ]
        ],
        colWidths=[
            CONTENT_WIDTH / 3,
            CONTENT_WIDTH / 3,
            CONTENT_WIDTH / 3
        ]
    )

    event_details.setStyle(TableStyle([
        ("SPAN", (0, 1), (1, 1)),
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6)
    ]))

    return event_details

def build_instructions(
    pull_sheet: dict,
    styles: dict
) -> Table | None:
    """Build the general warehouse instructions section."""

    instructions = pull_sheet.get("instructions")

    if not instructions or not instructions.strip():
        return None

    content = [
        Paragraph(
            "GENERAL INSTRUCTIONS",
            styles["label"]
        ),
        Spacer(1, 4),
        Paragraph(
            safe_text(instructions).replace("\n", "<br/>"),
            styles["body"]
        )
    ]

    table = Table(
        [[content]],
        colWidths=[CONTENT_WIDTH]
    )

    table.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BACKGROUND),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10)
    ]))

    return table

def build_summary(data: dict, styles: dict) -> Table:
    """Display the total unique items and requested quantity."""

    unique_items = [
        Paragraph(
            "UNIQUE ITEMS",
            styles["label"]
        ),
        Paragraph(
            str(data["total_items"]),
            styles["summary_value"]
        )
    ]

    total_quantity = [
        Paragraph(
            "TOTAL QUANTITY",
            styles["label"]
        ),
        Paragraph(
            str(data["total_quantity"]),
            styles["summary_value"]
        )
    ]

    summary = Table(
        [[unique_items, total_quantity]],
        colWidths=[
            CONTENT_WIDTH * 0.25,
            CONTENT_WIDTH * 0.75
        ]
    )

    summary.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0),
        ("TOPPADDING", (0, 0), (-1, -1), 0),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 0)
    ]))

    return summary

def build_checkbox() -> Drawing:
    """Create an empty printable checkbox."""

    size = 14

    checkbox = Drawing(size, size)

    checkbox.add(
        Rect(
            0,
            0,
            size,
            size,
            strokeColor=PRIMARY_COLOR,
            strokeWidth=1,
            fillColor=None
        )
    )

    return checkbox

def build_photo_placeholder(styles: dict) -> Table:
    """Display a placeholder for unavailable photographs."""

    placeholder = Table(
        [[
            Paragraph(
                "No photo available",
                styles["photo_placeholder"]
            )
        ]],
        colWidths=[PHOTO_WIDTH],
        rowHeights=[PHOTO_HEIGHT]
    )

    placeholder.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), LIGHT_BACKGROUND),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (-1, -1), "CENTER"),
        ("BOX", (0, 0), (-1, -1), 0.5, BORDER_COLOR)
    ]))

    return placeholder

def build_item_photo(
    item: dict,
    styles: dict
) -> Table:
    """Build an inventory photograph or fallback placeholder."""

    storage_path = item.get("photo_storage_path")

    # Handle items without photographs
    if not storage_path:
        return build_photo_placeholder(styles)

    try:
        # Resolve and validate the stored photograph path
        file_path = resolve_inventory_photo_path(
            storage_path
        )

        # Open and process the photograph
        with PILImage.open(file_path) as original:

            # Correct photograph orientation
            image = ImageOps.exif_transpose(original)

            # Resize while preserving proportions
            image.thumbnail(
                (PHOTO_MAX_PIXELS, PHOTO_MAX_PIXELS),
                PILImage.Resampling.LANCZOS
            )

            # Place transparent images on a white background
            image = image.convert("RGBA")

            background = PILImage.new(
                "RGB",
                image.size,
                "white"
            )

            background.paste(
                image,
                mask=image.getchannel("A")
            )

            # Save the processed photograph in memory
            image_buffer = BytesIO()

            background.save(
                image_buffer,
                format="JPEG",
                quality=85
            )

            image_buffer.seek(0)

            # Calculate proportional PDF dimensions
            width, height = background.size

            scale = min(
                PHOTO_WIDTH / width,
                PHOTO_HEIGHT / height
            )

            pdf_image = PDFImage(
                image_buffer,
                width=width * scale,
                height=height * scale
            )

        # Center the photograph inside its allocated space
        photo_table = Table(
            [[pdf_image]],
            colWidths=[PHOTO_WIDTH],
            rowHeights=[PHOTO_HEIGHT]
        )

        photo_table.setStyle(TableStyle([
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 0),
            ("RIGHTPADDING", (0, 0), (-1, -1), 0),
            ("TOPPADDING", (0, 0), (-1, -1), 0),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 0)
        ]))

        return photo_table

    except (
        OSError,
        RuntimeError,
        ValueError,
        PILImage.DecompressionBombError
    ) as exc:

        logger.warning(
            "Unable to embed photograph for inventory item %s: %s",
            item.get("inventory_item_id"),
            exc
        )

        return build_photo_placeholder(styles)

def build_items_table(data: dict, styles: dict) -> Table:
    """Build the finalized inventory item table."""

    rows = [
        [
            Paragraph(
                "ITEM / DESCRIPTION",
                styles["table_header"]
            ),
            "",
            Paragraph(
                "QTY",
                styles["table_header_center"]
            ),
            Paragraph(
                "PICKED",
                styles["table_header_center"]
            )
        ]
    ]

    for item in data["items"]:

        # Item name
        description = [
            Paragraph(
                safe_text(item["item_name"]),
                styles["item_name"]
            )
        ]

        # Item colors and dimensions
        details = [
            safe_text(value)
            for value in [
                item.get("item_colors"),
                item.get("item_size")
            ]
            if value
        ]

        if details:
            description.append(
                Paragraph(
                    " | ".join(details),
                    styles["item_details"]
                )
            )

        # Additional item description
        if item.get("item_description"):
            description.append(Spacer(1, 3))

            description.append(
                Paragraph(
                    safe_text(
                        item["item_description"]
                    ).replace("\n", "<br/>"),
                    styles["item_details"]
                )
            )

        # Item-specific warehouse instructions
        if item.get("notes"):
            description.append(Spacer(1, 5))

            description.append(
                Paragraph(
                    "<b>Notes:</b> " +
                    safe_text(
                        item["notes"]
                    ).replace("\n", "<br/>"),
                    styles["item_notes"]
                )
            )

        rows.append([
            build_item_photo(item, styles),
            description,
            Paragraph(
                str(item["quantity"]),
                styles["item_quantity"]
            ),
            build_checkbox()
        ])

    table = Table(
        rows,
        colWidths=[
            92,
            CONTENT_WIDTH - 92 - 52 - 58,
            52,
            58
        ],
        repeatRows=1,
        splitByRow=1
    )

    table.setStyle(TableStyle([
        # Header
        ("SPAN", (0, 0), (1, 0)),
        ("BACKGROUND", (0, 0), (-1, 0), PRIMARY_COLOR),

        # Alignment
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (2, 1), (-1, -1), "CENTER"),

        # Header spacing
        ("TOPPADDING", (0, 0), (-1, 0), 9),
        ("BOTTOMPADDING", (0, 0), (-1, 0), 9),

        # Item spacing
        ("TOPPADDING", (0, 1), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 1), (-1, -1), 10),

        # Horizontal row dividers
        ("LINEBELOW", (0, 1), (-1, -1), 0.5, BORDER_COLOR)
    ]))

    return table

def build_signatures(styles: dict) -> list:
    """Build the warehouse sign-off section."""

    signatures = Table(
        [
            ["", "", ""],
            [
                Paragraph(
                    "Prepared by / Signature",
                    styles["item_details"]
                ),
                "",
                Paragraph(
                    "Verified by / Signature",
                    styles["item_details"]
                )
            ],
            ["", "", ""],
            [
                Paragraph(
                    "Completion date",
                    styles["item_details"]
                ),
                "",
                ""
            ]
        ],
        colWidths=[
            (CONTENT_WIDTH - 30) / 2,
            30,
            (CONTENT_WIDTH - 30) / 2
        ],
        rowHeights=[30, 18, 30, 18]
    )

    signatures.setStyle(TableStyle([
        ("LINEBELOW", (0, 0), (0, 0), 0.7, SECONDARY_COLOR),
        ("LINEBELOW", (2, 0), (2, 0), 0.7, SECONDARY_COLOR),
        ("LINEBELOW", (0, 2), (0, 2), 0.7, SECONDARY_COLOR),

        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 0),
        ("RIGHTPADDING", (0, 0), (-1, -1), 0)
    ]))

    return [
        Spacer(1, 24),
        Paragraph(
            "WAREHOUSE SIGN-OFF",
            styles["label"]
        ),
        signatures
    ]

def draw_footer(canvas, document, pull_sheet: dict):
    """Draw the footer on every PDF page."""

    canvas.saveState()

    page_width, _ = document.pagesize

    left = document.leftMargin
    right = page_width - document.rightMargin

    # Horizontal divider
    canvas.setStrokeColor(BORDER_COLOR)
    canvas.setLineWidth(0.5)
    canvas.line(left, 38, right, 38)

    # Footer text
    canvas.setFont("Helvetica", 8)
    canvas.setFillColor(SECONDARY_COLOR)

    revision = pull_sheet["revision_number"]

    canvas.drawString(
        left,
        25,
        f"Warehouse Pull Sheet | Revision {revision:02d}"
    )

    canvas.drawRightString(
        right,
        25,
        f"Page {document.page}"
    )

    canvas.restoreState()

def generate_pull_sheet_pdf(data: dict) -> bytes:
    """Generate a warehouse pull sheet from finalized data."""

    buffer = BytesIO()

    document = SimpleDocTemplate(
        buffer,
        pagesize=letter,
        rightMargin=PAGE_MARGIN,
        leftMargin=PAGE_MARGIN,
        topMargin=PAGE_MARGIN,
        bottomMargin=PAGE_MARGIN
    )

    styles = build_styles()
    pull_sheet = data["pull_sheet"]

    elements = []

    # Document header
    elements.append(
        build_header(pull_sheet, styles)
    )

    elements.append(Spacer(1, 18))

    # Event name
    elements.append(
        Paragraph(
            safe_text(pull_sheet["event_name"]),
            styles["event_name"]
        )
    )

    # Event information
    elements.append(Spacer(1, 12))

    elements.append(
        build_event_details(pull_sheet, styles)
    )

    # General warehouse instructions
    instructions = build_instructions(
        pull_sheet,
        styles
    )

    if instructions is not None:
        elements.append(Spacer(1, 14))
        elements.append(instructions)

    # Quantity summary
    elements.append(Spacer(1, 18))

    elements.append(
        build_summary(data, styles)
    )

    elements.append(Spacer(1, 16))

    # Inventory items
    elements.append(
        build_items_table(data, styles)
    )

    # Warehouse sign-off
    elements.append(
        KeepTogether(
            build_signatures(styles)
        )
    )

    def footer(canvas, doc):
        draw_footer(canvas, doc, pull_sheet)

    document.build(
        elements,
        onFirstPage=footer,
        onLaterPages=footer
    )

    return buffer.getvalue()