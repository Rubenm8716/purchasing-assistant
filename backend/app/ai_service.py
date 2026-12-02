import os
from pathlib import Path
from dotenv import load_dotenv
from openai import AsyncOpenAI

load_dotenv(
    Path(__file__).resolve().parents[2] / ".env"
)

client = AsyncOpenAI(
    api_key=os.getenv("OPENAI_API_KEY")
)

GENERAL_INSTRUCTIONS = """
You are an internal purchasing assistant for an
event production company.

Help employees with work-related questions,
purchasing procedures, and general purchasing guidance.

Keep responses clear, concise, and professional.
Do not invent company policies.
Do not authorize or approve purchases.
"""

PURCHASE_INSTRUCTIONS = """
You are an internal purchasing assistant responsible
for gathering information about employee purchases.

Collect the following information:
- Job or project name
- Item description
- Purchase amount
- Reason for the purchase
- Whether the purchase has already been made

Ask follow-up questions for missing information.
Do not ask for information already provided.
Do not invent company policies.
Do not authorize or approve purchases.
"""

async def generate_response(
    messages: list[dict],
    mode: str
) -> str:

    if mode == "purchase":
        instructions = PURCHASE_INSTRUCTIONS
    else:
        instructions = GENERAL_INSTRUCTIONS

    response = await client.responses.create(
        model="gpt-5.4-mini",
        instructions=instructions,
        input=messages,
        max_output_tokens=500,
        store=False
    )

    return response.output_text