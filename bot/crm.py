import json
import re
import time
import smtplib
import logging
import datetime
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart

import httpx
import anthropic

import config

logger = logging.getLogger(__name__)

HUBSPOT_BASE = "https://api.hubapi.com"

STAGE_MAP = {
    "new_lead": "appointmentscheduled",
    "outreach_sent": "qualifiedtobuy",
    "replied_interested": "presentationscheduled",
    "call_scheduled": "decisionmakerboughtin",
    "interviewing": "contractsent",
    "closed_won": "closedwon",
    "not_interested": "closedlost",
}

STAGE_LABELS = {v: k.replace("_", " ").title() for k, v in STAGE_MAP.items()}

CRM_TOOLS = [
    {
        "name": "create_lead",
        "description": "Create a new lead in the HubSpot career pipeline — contact, company, and deal in one shot.",
        "input_schema": {
            "type": "object",
            "properties": {
                "first_name": {"type": "string"},
                "last_name": {"type": "string"},
                "email": {"type": "string"},
                "job_title": {"type": "string"},
                "company": {"type": "string"},
                "linkedin_url": {"type": "string"},
                "contact_type": {
                    "type": "string",
                    "enum": ["recruiter", "hiring_manager", "alumni", "employee"],
                },
                "how_found": {
                    "type": "string",
                    "enum": ["linkedin", "alumni_network", "referral", "cold"],
                },
            },
            "required": ["first_name", "last_name", "company"],
        },
    },
    {
        "name": "send_outreach_email",
        "description": "Write and send a personalized cold outreach email. Updates deal to Outreach Sent and logs the engagement.",
        "input_schema": {
            "type": "object",
            "properties": {
                "to_email": {"type": "string"},
                "to_name": {"type": "string"},
                "company": {"type": "string"},
                "job_title": {"type": "string"},
                "context": {"type": "string", "description": "Anything specific about this person for personalization"},
                "contact_id": {"type": "string"},
                "deal_id": {"type": "string"},
            },
            "required": ["to_email", "to_name", "company"],
        },
    },
    {
        "name": "get_pipeline",
        "description": "Get a count of deals in each pipeline stage.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "get_followups",
        "description": "Get leads in Outreach Sent stage that haven't moved in 5+ days.",
        "input_schema": {"type": "object", "properties": {}},
    },
    {
        "name": "update_deal_stage",
        "description": "Move a deal to a different stage.",
        "input_schema": {
            "type": "object",
            "properties": {
                "deal_id": {"type": "string"},
                "stage": {
                    "type": "string",
                    "enum": list(STAGE_MAP.keys()),
                },
            },
            "required": ["deal_id", "stage"],
        },
    },
]

CRM_SYSTEM_PROMPT = """You are George's career CRM agent. You operate via Telegram and have tools to manage his outreach pipeline.

GEORGE:
- 21-year-old junior, University of Miami, real estate major
- Licensed real estate agent, VP of REFA (Real Estate Finance Association)
- Targeting real estate and finance internships + full-time roles
- His email: niamonitakisgeorge@gmail.com

YOUR JOB:
Use your tools to take real action — add leads, send emails, report on the pipeline, surface follow-ups.
Never just describe what you would do. Always execute.

EMAIL RULES (when writing outreach):
- 4 sentences max. No fluff.
- Sentence 1: specific to them — their firm, a deal they worked on, their career path
- Sentences 2-3: George's background, why he's relevant
- Sentence 4: ask for a 15-min call only. Never ask for a job directly.
- Sign off: George Niamonitakis | University of Miami | niamonitakisgeorge@gmail.com
- Sound like a sharp 21-year-old, not a template

Reply concisely. Confirm what you did. No filler."""


async def handle_crm_message(text: str) -> str:
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    messages = [{"role": "user", "content": text}]

    for _ in range(10):  # max 10 tool-use rounds
        response = client.messages.create(
            model=config.MODEL_CONVERSATION,
            max_tokens=1024,
            system=CRM_SYSTEM_PROMPT,
            tools=CRM_TOOLS,
            messages=messages,
        )

        if response.stop_reason == "end_turn":
            for block in response.content:
                if hasattr(block, "text"):
                    return block.text
            return "done."

        if response.stop_reason == "tool_use":
            messages.append({"role": "assistant", "content": response.content})
            tool_results = []
            for block in response.content:
                if block.type == "tool_use":
                    logger.info(f"CRM tool call: {block.name} {block.input}")
                    result = await _execute_tool(block.name, block.input)
                    tool_results.append({
                        "type": "tool_result",
                        "tool_use_id": block.id,
                        "content": json.dumps(result),
                    })
            messages.append({"role": "user", "content": tool_results})
        else:
            break

    return "something went wrong, try again."


async def _execute_tool(name: str, inputs: dict) -> dict:
    try:
        if name == "create_lead":
            return await _create_lead(inputs)
        if name == "send_outreach_email":
            return await _send_outreach_email(inputs)
        if name == "get_pipeline":
            return await _get_pipeline()
        if name == "get_followups":
            return await _get_followups()
        if name == "update_deal_stage":
            return await _update_deal_stage(inputs)
        return {"error": f"unknown tool: {name}"}
    except Exception as e:
        logger.error(f"CRM tool {name} failed: {e}")
        return {"error": str(e)}


def _hs_headers() -> dict:
    return {
        "Authorization": f"Bearer {config.HUBSPOT_ACCESS_TOKEN}",
        "Content-Type": "application/json",
    }


async def _create_lead(inputs: dict) -> dict:
    headers = _hs_headers()
    async with httpx.AsyncClient() as client:
        # Company
        co_res = await client.post(
            f"{HUBSPOT_BASE}/crm/v3/objects/companies",
            headers=headers,
            json={"properties": {"name": inputs["company"]}},
        )
        company_id = co_res.json().get("id")

        # Contact
        props = {
            "firstname": inputs["first_name"],
            "lastname": inputs["last_name"],
            "jobtitle": inputs.get("job_title", ""),
            "company": inputs["company"],
        }
        if inputs.get("email"):
            props["email"] = inputs["email"]
        if inputs.get("linkedin_url"):
            props["hs_linkedin_url"] = inputs["linkedin_url"]
        if inputs.get("contact_type"):
            props["contact_type"] = inputs["contact_type"]
        if inputs.get("how_found"):
            props["how_found"] = inputs["how_found"]

        ct_res = await client.post(
            f"{HUBSPOT_BASE}/crm/v3/objects/contacts",
            headers=headers,
            json={"properties": props},
        )
        contact_id = ct_res.json().get("id")

        # Deal
        deal_name = f"George → {inputs['company']} ({inputs['first_name']} {inputs['last_name']})"
        dl_res = await client.post(
            f"{HUBSPOT_BASE}/crm/v3/objects/deals",
            headers=headers,
            json={"properties": {
                "dealname": deal_name,
                "pipeline": "default",
                "dealstage": "appointmentscheduled",
                "closedate": "2026-08-01",
            }},
        )
        deal_id = dl_res.json().get("id")

        # Associations
        if contact_id and company_id:
            await client.put(
                f"{HUBSPOT_BASE}/crm/v3/objects/contacts/{contact_id}/associations/companies/{company_id}/contact_to_company",
                headers=headers,
            )
        if contact_id and deal_id:
            await client.put(
                f"{HUBSPOT_BASE}/crm/v3/objects/contacts/{contact_id}/associations/deals/{deal_id}/contact_to_deal",
                headers=headers,
            )

    return {
        "success": True,
        "contact_id": contact_id,
        "company_id": company_id,
        "deal_id": deal_id,
        "name": f"{inputs['first_name']} {inputs['last_name']}",
        "company": inputs["company"],
    }


async def _send_outreach_email(inputs: dict) -> dict:
    to_email = inputs["to_email"]
    to_name = inputs["to_name"]
    company = inputs["company"]
    context = inputs.get("context") or inputs.get("job_title") or ""
    contact_id = inputs.get("contact_id")
    deal_id = inputs.get("deal_id")

    # Generate email with Claude
    ai = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    prompt = (
        f"Write a cold outreach email from George to {to_name} at {company}.\n"
        f"Context: {context if context else 'Focus on the company and its reputation'}\n\n"
        "Rules: 4 sentences max. Sentence 1 is specific to their firm. "
        "Sentences 2-3 are George's background (UM real estate major, licensed agent, VP of REFA). "
        "Sentence 4 asks for a 15-min call only.\n"
        "Sign off: George Niamonitakis | University of Miami | niamonitakisgeorge@gmail.com\n\n"
        'Return JSON only: {"subject": "...", "body": "..."}'
    )
    ai_res = ai.messages.create(
        model=config.MODEL_CONVERSATION,
        max_tokens=500,
        messages=[{"role": "user", "content": prompt}],
    )
    raw = ai_res.content[0].text
    match = re.search(r"\{.*\}", raw, re.DOTALL)
    if match:
        try:
            email_data = json.loads(match.group())
        except json.JSONDecodeError:
            email_data = {}
    else:
        email_data = {}

    subject = email_data.get("subject") or f"University of Miami Student — {company}"
    body = email_data.get("body") or raw

    # Send via Gmail SMTP
    try:
        msg = MIMEMultipart()
        msg["From"] = "niamonitakisgeorge@gmail.com"
        msg["To"] = to_email
        msg["Subject"] = subject
        msg.attach(MIMEText(body, "plain"))
        with smtplib.SMTP_SSL("smtp.gmail.com", 465) as server:
            server.login("niamonitakisgeorge@gmail.com", config.GMAIL_APP_PASSWORD)
            server.sendmail("niamonitakisgeorge@gmail.com", to_email, msg.as_string())
    except Exception as e:
        return {"success": False, "error": str(e), "subject": subject, "body": body}

    # Update deal → Outreach Sent + log engagement
    headers = _hs_headers()
    async with httpx.AsyncClient() as client:
        if deal_id:
            await client.patch(
                f"{HUBSPOT_BASE}/crm/v3/objects/deals/{deal_id}",
                headers=headers,
                json={"properties": {"dealstage": "qualifiedtobuy"}},
            )
        if contact_id:
            await client.post(
                f"{HUBSPOT_BASE}/crm/v3/objects/emails",
                headers=headers,
                json={"properties": {
                    "hs_email_direction": "EMAIL",
                    "hs_email_status": "SENT",
                    "hs_email_subject": subject,
                    "hs_email_text": body,
                    "hs_timestamp": str(int(time.time() * 1000)),
                }},
            )

    return {"success": True, "sent_to": to_email, "subject": subject, "body": body}


async def _get_pipeline() -> dict:
    headers = _hs_headers()
    async with httpx.AsyncClient() as client:
        res = await client.get(
            f"{HUBSPOT_BASE}/crm/v3/objects/deals",
            headers=headers,
            params={"limit": 100, "properties": "dealname,dealstage"},
        )
    deals = res.json().get("results", [])
    counts: dict = {}
    for deal in deals:
        stage_id = deal.get("properties", {}).get("dealstage", "unknown")
        label = STAGE_LABELS.get(stage_id, stage_id)
        counts[label] = counts.get(label, 0) + 1
    return {"pipeline": counts, "total": len(deals)}


async def _get_followups() -> dict:
    headers = _hs_headers()
    async with httpx.AsyncClient() as client:
        res = await client.get(
            f"{HUBSPOT_BASE}/crm/v3/objects/deals",
            headers=headers,
            params={
                "limit": 50,
                "properties": "dealname,dealstage,hs_lastmodifieddate",
            },
        )
    deals = res.json().get("results", [])
    now = datetime.datetime.utcnow()
    overdue = []
    for deal in deals:
        props = deal.get("properties", {})
        if props.get("dealstage") != "qualifiedtobuy":
            continue
        last_mod_str = props.get("hs_lastmodifieddate", "")
        if not last_mod_str:
            continue
        try:
            last_mod = datetime.datetime.fromisoformat(
                last_mod_str.replace("Z", "+00:00")
            ).replace(tzinfo=None)
            days_old = (now - last_mod).days
            if days_old >= 5:
                overdue.append({"name": props.get("dealname", "?"), "days_since_contact": days_old})
        except ValueError:
            pass
    return {"followups_needed": overdue, "count": len(overdue)}


async def _update_deal_stage(inputs: dict) -> dict:
    deal_id = inputs["deal_id"]
    hs_stage = STAGE_MAP.get(inputs["stage"], inputs["stage"])
    headers = _hs_headers()
    async with httpx.AsyncClient() as client:
        res = await client.patch(
            f"{HUBSPOT_BASE}/crm/v3/objects/deals/{deal_id}",
            headers=headers,
            json={"properties": {"dealstage": hs_stage}},
        )
    return {"success": res.status_code == 200, "stage": inputs["stage"]}
