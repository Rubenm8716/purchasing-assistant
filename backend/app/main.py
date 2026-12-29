

from fastapi import FastAPI, Form, File, UploadFile, Depends
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from fastapi import HTTPException
from PIL import Image, UnidentifiedImageError
from io import BytesIO
from pathlib import Path

from app.auth import router as auth_router, get_current_user

#from fastapi import Depends
from app.permissions import require_role

from app.admin import router as admin_router

from app.permissions import require_password_changed

from app.purchases import router as purchases_router

from app.conversations import router as conversations_router

from app.conversations import save_assistant_message
from uuid import UUID

from app.conversations import get_chat_context
from app.ai_service import generate_response

from app.inventory import router as inventory_router

from app.events import router as events_router

from app.cart import router as cart_router

from app.inventory import router as inventory_router
from app.inventory_management import router as inventory_management_router

from app.inventory_classifications import router as inventory_classifications_router

from app.inventory_media import router as inventory_media_router

from app.inventory_families import router as inventory_families_router

app = FastAPI(title="Purchasing Assistant API")

app.include_router(auth_router)
app.include_router(admin_router)
app.include_router(purchases_router)

app.include_router(conversations_router)

app.include_router(inventory_router)

app.include_router(inventory_management_router)

app.include_router(events_router)

app.include_router(cart_router)

app.include_router(inventory_classifications_router)

app.include_router(inventory_media_router)

app.include_router(inventory_families_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE"],
    allow_headers=["Content-Type"],
)

@app.get("/health")
def health_check():
    return {"status": "ok"}


# Pydantic Classes
class Message(BaseModel):
    role: str
    content: str

class ChatRequest(BaseModel):
    messages: list[Message]


# Receipt info for verication
MAX_FILE_SIZE = 10 * 1024 * 1024  # 10 MB

ALLOWED_EXTENSIONS = {
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".pdf",
}

IMAGE_FORMATS = {
    ".jpg": "JPEG",
    ".jpeg": "JPEG",
    ".png": "PNG",
    ".webp": "WEBP",
}


async def validate_receipt(file: UploadFile):
    filename = file.filename or ""
    extension = Path(filename).suffix.lower()

    # 1. Check the file extension
    if extension not in ALLOWED_EXTENSIONS:
        raise HTTPException(
            status_code=400,
            detail=f"Unsupported file type: {filename}"
        )

    # 2. Read up to 10 MB + 1 byte
    contents = await file.read(MAX_FILE_SIZE + 1)

    if not contents:
        raise HTTPException(
            status_code=400,
            detail=f"File is empty: {filename}"
        )

    if len(contents) > MAX_FILE_SIZE:
        raise HTTPException(
            status_code=413,
            detail=f"File exceeds 10 MB: {filename}"
        )

    # 3. Verify image contents
    if extension in IMAGE_FORMATS:
        try:
            with Image.open(BytesIO(contents)) as image:
                if image.format != IMAGE_FORMATS[extension]:
                    raise HTTPException(
                        status_code=400,
                        detail=f"File format does not match extension: {filename}"
                    )

                image.verify()

        except (UnidentifiedImageError, OSError, ValueError):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid image file: {filename}"
            )

    # 4. Basic PDF signature check
    elif extension == ".pdf":
        if not contents.startswith(b"%PDF-"):
            raise HTTPException(
                status_code=400,
                detail=f"Invalid PDF file: {filename}"
            )

    # Reset the file position for later processing
    await file.seek(0)


@app.post("/chat")
async def chat(
    messages: str = Form(...),
    conversation_id: UUID = Form(...),
    receipts: list[UploadFile] | None = File(None),
    #current_user: dict = Depends(get_current_user)
    current_user: dict = Depends(require_password_changed)
):
    # Convert the JSON string into validated messages
    #request = ChatRequest.model_validate_json(messages)
    request = ChatRequest.model_validate_json(
        '{"messages":' + messages + '}'
    )

    messages = request.messages
    if not messages:
        return{"response": "Please send a message."}

    context = get_chat_context(
        conversation_id,
        current_user["id"]
    )

    # Receipt verification
    if receipts:
        for file in receipts:
            await validate_receipt(file)

        filenames = [file.filename for file in receipts]

        response = (
            f"Validated {len(receipts)} file(s): "
            f"{', '.join(filenames)}"
        )
    else:
        response = await generate_response(
            messages=context["messages"],
            mode=context["mode"]
        )

    # Save the assistant's response to PostgreSQL
    save_assistant_message(
        conversation_id,
        response,
        current_user["id"]
    )

    return {"response": response}


# Test Functions
@app.get("/test/admin")
def test_admin(
    user: dict = Depends(require_role("admin"))
):
    return {
        "message": "Admin access granted",
        "user": user["name"],
        "role": user["role"]
    }


@app.get("/test/manager")
def test_manager(
    user: dict = Depends(require_role("manager", "admin"))
):
    return {
        "message": "Manager access granted",
        "user": user["name"],
        "role": user["role"]
    }
