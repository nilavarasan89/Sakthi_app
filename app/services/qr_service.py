import io
import os
import secrets
import qrcode
from PIL import Image, ImageDraw, ImageFont
from app.core.config import settings

def generate_qr_token() -> str:
    return secrets.token_urlsafe(12)

def build_qr_payload(machine_id: str, qr_token: str) -> str:
    """
    Deep link format encoding machine ID and revocable token.
    Never exposes confidential specifications or passwords directly inside the QR payload.
    """
    return f"mechastra://machine/{machine_id}?token={qr_token}"

def generate_machine_qr_png(
    machine_id: str,
    qr_payload: str,
    machine_name: str,
    manufacturer: str = "",
    model_number: str = "",
    output_dir: str = None
) -> bytes:
    """
    Generates a crisp industrial asset tag PNG containing the scannable QR code
    and human-readable Machine ID / Name header, saves it to disk, and returns PNG bytes.
    """
    qr = qrcode.QRCode(
        version=1,
        error_correction=qrcode.constants.ERROR_CORRECT_H,
        box_size=10,
        border=3,
    )
    qr.add_data(qr_payload)
    qr.make(fit=True)
    qr_img = qr.make_image(fill_color="#0B192C", back_color="white").convert("RGB")
    qr_w, qr_h = qr_img.size

    card_w = max(qr_w + 80, 440)
    card_h = qr_h + 150
    card = Image.new("RGB", (card_w, card_h), "white")
    draw = ImageDraw.Draw(card)

    # Navy Header + Orange Stripe
    draw.rectangle([0, 0, card_w, 64], fill="#0B192C")
    draw.rectangle([0, 64, card_w, 70], fill="#FF6500")

    try:
        font_bold = ImageFont.truetype(r"C:\Windows\Fonts\arialbd.ttf", 20)
        font_med = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 14)
        font_small = ImageFont.truetype(r"C:\Windows\Fonts\arial.ttf", 12)
    except Exception:
        font_bold = ImageFont.load_default()
        font_med = ImageFont.load_default()
        font_small = ImageFont.load_default()

    draw.text((20, 12), f"MECHASTRA • {machine_id}", fill="#FF8A00", font=font_bold)
    draw.text((20, 38), machine_name[:42], fill="white", font=font_med)

    # Paste centered QR
    qr_x = (card_w - qr_w) // 2
    card.paste(qr_img, (qr_x, 82))

    # Footer metadata
    footer_y = 82 + qr_h + 8
    info_line = f"{manufacturer} {model_number}".strip() or f"Asset ID: {machine_id}"
    draw.text((20, footer_y), info_line[:52], fill="#1C2530", font=font_med)
    draw.text((20, footer_y + 22), "Scan with MECHASTRA App to view profile, manuals & Ask AI", fill="#6B7A90", font=font_small)

    # Border
    draw.rectangle([0, 0, card_w - 1, card_h - 1], outline="#0B192C", width=3)

    save_dir = output_dir or str(settings.QR_DIR)
    os.makedirs(save_dir, exist_ok=True)
    file_path = os.path.join(save_dir, f"{machine_id}.png")
    card.save(file_path, format="PNG")

    buf = io.BytesIO()
    card.save(buf, format="PNG")
    return buf.getvalue()

