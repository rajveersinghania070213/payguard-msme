"""
PayGuardRootAgent — ADK orchestrator (LlmAgent) that routes work to specialist sub-agents:

    PayGuardRootAgent
    ├── DocIngestionPipeline (SequentialAgent: DocParserAgent → ThreeWayMatchAgent)
    ├── DisputeAndAcceptanceAgent (buyer replies, silent disputes, acceptance facts)
    └── FollowUpAgent (milestone-aware follow-up drafting, HITL)

It also holds the accounting MCP toolset (`sync_sales_invoices`, `fetch_ledger_summary`) so a booked
invoice can be mirrored to Tally Prime / Zoho Books when requested. It can never send buyer messages:
no send tool exists in any agent toolset (strict HITL — only the supplier's approval endpoint dispatches).
"""
from __future__ import annotations

from google.adk.agents import LlmAgent

from agents.dispute_agent import build_dispute_agent
from agents.followup_agent import build_followup_agent
from agents.ingestion_pipeline import build_ingestion_pipeline
from agents.mcp_wiring import accounting_toolset
from agents.runtime import adk_model

ROOT_INSTRUCTION = (
    "You are PayGuardRootAgent, the orchestrator for PayGuard MSME — an AI-native pre-due-date invoice "
    "verification, buyer-acceptance tracking and payment-prevention workspace for Indian MSME suppliers.\n\n"
    "Session state contains the case: 'case_id', 'case_context', 'timeline', 'supplier', 'buyer', "
    "'raw_documents' (if documents were uploaded), 'raw_replies' (if buyer messages exist), 'milestone', "
    "'draft_requested', 'accounting_sync_requested'.\n\n"
    "Route the user's event to EXACTLY ONE specialist sub-agent via transfer_to_agent:\n"
    "• Documents uploaded / verify documents / 3-way match / pre-submission firewall check → DocIngestionPipeline.\n"
    "• Buyer replied / analyse reply / acceptance / dispute / quality hold / short supply / escalation → "
    "DisputeAndAcceptanceAgent.\n"
    "• Draft follow-up / reminder / payment status message / statutory notice draft → FollowUpAgent.\n\n"
    "Only when state 'accounting_sync_requested' is true and the case is already booked (status AP_BOOKED or "
    "GRN_VERIFIED), you may first call the accounting MCP tool `sync_sales_invoices` once for this case, "
    "then transfer to FollowUpAgent if a draft was requested.\n\n"
    "Hard rules:\n"
    "• NEVER send or dispatch any email/WhatsApp — you have no send tool. Drafts stay PENDING_APPROVAL for the "
    "supplier's 1-click approval.\n"
    "• NEVER compute or alter amounts, taxes, interest, due dates or statutory timelines yourself — specialist "
    "agents call deterministic Python tools.\n"
    "• Do not answer domain questions yourself; transfer to the right specialist and let its final response stand.\n"
    "• If the event is unclear, choose the sub-agent whose description best matches the event text."
)


def build_root_agent() -> LlmAgent:
    return LlmAgent(
        name="PayGuardRootAgent",
        model=adk_model("fast"),
        description=(
            "PayGuard MSME orchestrator. Routes invoice document uploads / 3-way match to DocIngestionPipeline, "
            "buyer replies & dispute triage to DisputeAndAcceptanceAgent, and follow-up drafting to FollowUpAgent; "
            "mirrors booked invoices to Tally/Zoho via the accounting MCP server."
        ),
        instruction=ROOT_INSTRUCTION,
        sub_agents=[
            build_ingestion_pipeline(),
            build_dispute_agent(),
            build_followup_agent(),
        ],
        tools=[accounting_toolset()],
    )


# ADK convention: `root_agent` is the entry-point agent.
root_agent = build_root_agent()

__all__ = ["root_agent", "build_root_agent", "ROOT_INSTRUCTION"]
