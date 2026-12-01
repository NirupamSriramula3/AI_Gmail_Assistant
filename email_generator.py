import json
import re
import streamlit as st

from typing import TypedDict
from langchain_groq import ChatGroq
from langchain_core.messages import HumanMessage, SystemMessage
from langchain_core.tools import StructuredTool
from langgraph.graph import StateGraph, START, END, MessagesState
from langgraph.prebuilt import ToolNode, tools_condition


# ---------------------------------------------------------
# 1. Regular Python functions used as LangGraph tools.
# No decorators are used.
# ---------------------------------------------------------

def get_tone_guidance(tone: str) -> str:
    """Return writing guidance for the requested email tone."""

    tone_guidelines = {
        "Professional": (
            "Use clear, respectful business language. "
            "Be confident and courteous."
        ),
        "Formal": (
            "Use formal language, complete sentences, "
            "and a respectful structure."
        ),
        "Friendly": (
            "Use warm, approachable language while remaining appropriate."
        ),
        "Polite": (
            "Use considerate wording and make requests respectfully."
        ),
        "Persuasive": (
            "Explain the value of the request clearly without being pushy."
        ),
        "Concise": (
            "Keep the email short, direct, and easy to understand."
        ),
    }

    return tone_guidelines.get(
        tone,
        tone_guidelines["Professional"],
    )


def validate_email_draft(subject: str, body: str) -> str:
    """Check that the generated email has a subject and a meaningful body."""

    issues = []

    if not subject.strip():
        issues.append("The subject is empty.")

    if not body.strip():
        issues.append("The body is empty.")

    if len(subject) > 180:
        issues.append("The subject may be too long.")

    if len(body.strip()) < 15:
        issues.append("The body appears too short.")

    if issues:
        return "Please improve the draft: " + " ".join(issues)

    return (
        "The draft passed the basic completeness check. "
        "The user must still review the facts and wording."
    )


# ---------------------------------------------------------
# 2. Convert regular functions into LangChain tools.
# StructuredTool.from_function avoids @tool decorators.
# ---------------------------------------------------------

email_tools = [
    StructuredTool.from_function(
        func=get_tone_guidance,
        name="get_tone_guidance",
        description=(
            "Get writing guidance for a requested email tone. "
            "Call this before drafting the email."
        ),
    ),
    StructuredTool.from_function(
        func=validate_email_draft,
        name="validate_email_draft",
        description=(
            "Check whether an email subject and body are complete. "
            "Call this after preparing the draft and before returning it."
        ),
    ),
]


# ---------------------------------------------------------
# 3. LangGraph node.
# The LLM can call the tools through its tool-call interface.
# ---------------------------------------------------------

def create_agent_node():
    groq_llm = ChatGroq(
        api_key=st.secrets["groq"]["api_key"],
        model=st.secrets["groq"].get(
            "model",
            "openai/gpt-oss-120b",
        ),
        temperature=0.2,
    )

    llm_with_tools = groq_llm.bind_tools(email_tools)

    system_prompt = """
You are a professional email-writing assistant.

Your task is to create an email from the user's instructions.

Follow this workflow:
1. Call get_tone_guidance with the requested tone.
2. Prepare a complete email subject and body.
3. Call validate_email_draft with the subject and body.
4. If the validation tool identifies an issue, correct the draft.
5. Return the final result as a JSON object only.

The JSON must have exactly these two keys:
{
    "subject": "Email subject",
    "body": "Complete email body"
}

Important rules:
- Do not invent names, dates, facts, job titles, or commitments.
- If the user has not provided a detail, do not make one up.
- Use placeholders such as [Name] only when necessary.
- Do not send the email. You only prepare the draft.
- Do not include Markdown fences around the final JSON.
"""

    def agent_node(state: MessagesState):
        messages = [SystemMessage(content=system_prompt)]
        messages.extend(state["messages"])

        response = llm_with_tools.invoke(messages)

        return {"messages": [response]}

    return agent_node


# ---------------------------------------------------------
# 4. Build the LangGraph workflow.
# ---------------------------------------------------------

def build_email_graph():
    agent_node = create_agent_node()

    graph_builder = StateGraph(MessagesState)

    graph_builder.add_node("email_agent", agent_node)
    graph_builder.add_node("tools", ToolNode(email_tools))

    graph_builder.add_edge(START, "email_agent")

    graph_builder.add_conditional_edges(
        "email_agent",
        tools_condition,
        {
            "tools": "tools",
            END: END,
        },
    )

    graph_builder.add_edge("tools", "email_agent")

    return graph_builder.compile()


# ---------------------------------------------------------
# 5. Run the graph and extract the final JSON response.
# ---------------------------------------------------------

def generate_email(user_instruction: str, tone: str):
    email_graph = build_email_graph()

    user_message = f"""
Email requirements:
{user_instruction}

Required tone:
{tone}

Prepare the email draft now.
"""

    result = email_graph.invoke(
        {
            "messages": [
                HumanMessage(content=user_message)
            ]
        }
    )

    final_message = None

    for message in reversed(result["messages"]):
        if getattr(message, "type", "") == "ai" and not getattr(
            message, "tool_calls", []
        ):
            final_message = message
            break

    if final_message is None:
        raise ValueError("The agent did not return a final email draft.")

    content = final_message.content

    if isinstance(content, list):
        content = "".join(
            part.get("text", "")
            for part in content
            if isinstance(part, dict)
        )

    content = str(content).strip()
    content = re.sub(r"^```(?:json)?\s*", "", content)
    content = re.sub(r"\s*```$", "", content)

    try:
        email_data = json.loads(content)
    except json.JSONDecodeError:
        json_match = re.search(r"\{.*\}", content, re.DOTALL)

        if not json_match:
            raise ValueError(
                "The agent response was not valid JSON. Please try again."
            )

        email_data = json.loads(json_match.group(0))

    subject = email_data.get("subject", "").strip()
    body = email_data.get("body", "").strip()

    if not subject or not body:
        raise ValueError(
            "The agent returned an incomplete email. Please generate again."
        )

    return subject, body
