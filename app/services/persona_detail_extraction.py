from typing import Any, Dict

from loguru import logger

from utils import text_model


# Far more than a persona needs; there was no limit before.
MAX_TOKENS = 4000


async def extract_persona_details_from_prompt(
    prompt_text: str,
) -> Dict[str, Any]:
    """
    Analyzes a prompt to extract persona details like name, gender, description, and characteristics.
    """
    prompt = f'''Analyze the following text prompt and extract the persona's name, gender, a brief description for image generation, and a list of characteristics.
If no explicit name is mentioned, generate a concise, descriptive name that clearly indicates the persona's role or key trait, based on the description and characteristics. This name should *not* be a personal name unless explicitly provided in the prompt. For example, if the description is about an interviewer, the name could be 'Interviewer Bot'.

Prompt: {prompt_text}

Extract the information in the following JSON format. If a field cannot be determined, use null or an empty list:
{{
    "name": "string or null",
    "gender": "male, female, non-binary, or null",
    "description": "string or null",
    "characteristics": ["string", ...]
}}

JSON Output:'''

    if not text_model.available():
        # Not an error: a server without its own model runs the prompt as
        # written (see join_meeting).
        logger.info("No server text model: skipping persona extraction")
        return None

    try:
        content = await text_model.ask(
            [{"role": "system", "content": prompt}], max_tokens=MAX_TOKENS
        )
        extracted_data = text_model.read_object(content)

        # Apply default values and handle nulls/empty strings
        extracted_data["name"] = extracted_data.get("name") or "Bot"
        extracted_data["gender"] = extracted_data.get("gender") or "male"
        extracted_data["description"] = extracted_data.get("description") or prompt_text

        # Ensure characteristics is a list, default to empty list if null or not list
        characteristics = extracted_data.get("characteristics")
        extracted_data["characteristics"] = (
            characteristics if isinstance(characteristics, list) else []
        )
        return extracted_data
    except Exception as e:
        logger.error(f"Persona details not extracted: {type(e).__name__}")
        return None
