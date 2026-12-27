"""Pre-generated realistic sample brief for offline/no-API-key exploration.

Passed through the normal `build_traceable_analysis` pipeline so every
source quotation is verified verbatim against `SAMPLE_REQUEST_TEXT`.
"""

from __future__ import annotations

from typing import Any, Dict

from services.requirement_service import GeminiAnalysisResult, build_traceable_analysis

SAMPLE_PROJECT_NAME = "Online Clothing Store Website"

SAMPLE_REQUEST_TEXT = (
    "We need an online clothing store website where shoppers can browse collections, "
    "filter by size and colour, add items to their cart, pay online and track their orders. "
    "The store admin should be able to add, edit and remove products. "
    "Make the storefront public for anyone to browse, but only registered users can see anything on the site. "
    "Let’s launch soon with a clean modern design."
)


def build_sample_analysis_payload() -> Dict[str, Any]:
    """Return a validated, traceable analysis payload built from realistic sample data."""
    extraction = GeminiAnalysisResult(
        suggested_project_name=SAMPLE_PROJECT_NAME,
        project_summary=(
            "The customer wants an online clothing storefront with browsing, size and colour filtering, "
            "a shopping cart, online payments, order tracking, and admin product management. "
            "There is a direct access-rule contradiction between public browsing and login-only visibility, "
            "and key decisions such as payment gateway, tracking depth, content ownership, and target launch date remain missing."
        ),
        conflict_notes=[
            "Access-rule conflict: the request asks for a public storefront for anyone to browse while also stating that only registered users can see anything on the site."
        ],
        requirements=[
            {
                "ref_id": "R1",
                "title": "Browse Collections & Filter Products",
                "description": "Shoppers must be able to browse clothing collections and filter products by size and colour.",
                "classification": "CONFIRMED",
                "source_quote": "browse collections, filter by size and colour",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R2",
                "title": "Shopping Cart",
                "description": "Shoppers must be able to add clothing items to a shopping cart.",
                "classification": "CONFIRMED",
                "source_quote": "add items to their cart",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R3",
                "title": "Admin Product Management",
                "description": "Store administrators must be able to add, edit, and remove products.",
                "classification": "CONFIRMED",
                "source_quote": "The store admin should be able to add, edit and remove products.",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R4",
                "title": "Public vs Registered-Only Access",
                "description": "The request contradicts itself on whether visitors can browse without signing in or whether every page requires registration.",
                "classification": "UNCLEAR",
                "source_quote": "Make the storefront public for anyone to browse, but only registered users can see anything on the site.",
                "possible_interpretations": [
                    "Public catalog browsing for all visitors, with login required only at checkout and account pages",
                    "Closed members-only storefront where login is required before viewing any product or page",
                ],
                "conflict_flag": True,
            },
            {
                "ref_id": "R5",
                "title": "Order Tracking Depth",
                "description": "The request asks to let shoppers track orders without specifying the tracking experience.",
                "classification": "UNCLEAR",
                "source_quote": "track their orders",
                "possible_interpretations": [
                    "Basic order-status milestones (Placed, Packed, Shipped, Delivered)",
                    "Live courier API integration or real-time GPS map tracking",
                ],
                "conflict_flag": False,
            },
            {
                "ref_id": "R6",
                "title": "Timeline & Design Direction",
                "description": "The phrases “launch soon” and “clean modern design” are subjective and need concrete targets and references.",
                "classification": "UNCLEAR",
                "source_quote": "Let’s launch soon with a clean modern design.",
                "possible_interpretations": [
                    "MVP launch within 4–6 weeks using a minimalist monochrome catalog style",
                    "Longer launch window with custom editorial photography and animations",
                ],
                "conflict_flag": False,
            },
            {
                "ref_id": "R7",
                "title": "Payment Gateway & Methods",
                "description": "No payment provider (e.g., Razorpay, Stripe) or supported methods (UPI, cards, wallets, Cash on Delivery) were specified.",
                "classification": "MISSING",
                "source_quote": "",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
            {
                "ref_id": "R8",
                "title": "Product Data, Shipping & Returns Policy",
                "description": "Responsibility for product photos/descriptions, shipping charges, delivery regions, and return/exchange rules are missing.",
                "classification": "MISSING",
                "source_quote": "",
                "possible_interpretations": [],
                "conflict_flag": False,
            },
        ],
        clarification_questions=[
            {
                "requirement_ref": "R4",
                "priority": "High",
                "question": "Should visitors be able to browse collections publicly and log in only at checkout, or must every page require an account?",
                "reason": "Resolves the direct access contradiction before authentication and routing are designed.",
            },
            {
                "requirement_ref": "R7",
                "priority": "High",
                "question": "Which payment gateway and methods do you need (e.g., Razorpay or Stripe, supporting UPI, cards, or Cash on Delivery)?",
                "reason": "Online checkout cannot be estimated, configured, or tested without choosing a provider and methods.",
            },
            {
                "requirement_ref": "R5",
                "priority": "High",
                "question": "For order tracking, are basic status updates (Placed, Shipped, Delivered) enough, or do you need courier/live GPS integration?",
                "reason": "Live tracking and third-party courier APIs significantly change scope and cost.",
            },
            {
                "requirement_ref": "R6",
                "priority": "Medium",
                "question": "What exact launch date are you targeting, and can you share 2–3 storefront examples whose design you like?",
                "reason": "Replaces vague timing and style words with concrete milestones and visual references.",
            },
            {
                "requirement_ref": "R8",
                "priority": "Medium",
                "question": "Who will provide product photos, pricing, and inventory data, and what are your shipping and return rules?",
                "reason": "Avoids launch delays and clarifies checkout calculations and policy pages.",
            },
        ],
        deliverables=[
            {
                "requirement_ref": "R1",
                "description": "Product catalog with size and colour filtering",
                "dependency_note": "Catalog visibility depends on the access rules in REQ-004.",
            },
            {
                "requirement_ref": "R2",
                "description": "Shopping cart add/update/remove flow",
                "dependency_note": "Cart items use the product catalog in REQ-001.",
            },
            {
                "requirement_ref": "R3",
                "description": "Admin panel to add, edit, and remove products",
                "dependency_note": "",
            },
            {
                "requirement_ref": "R4",
                "description": "Storefront authentication & page-access rules",
                "dependency_note": "Blocked until public browsing vs login-only access conflict is resolved.",
            },
            {
                "requirement_ref": "R5",
                "description": "Customer order tracking view",
                "dependency_note": "Depends on basic status updates vs live courier/GPS tracking decision.",
            },
            {
                "requirement_ref": "R7",
                "description": "Online payment integration",
                "dependency_note": "Uses the cart total from REQ-002. Blocked until payment gateway and supported methods are confirmed.",
            },
        ],
    )

    return build_traceable_analysis(
        original_request=SAMPLE_REQUEST_TEXT,
        project_name_input=SAMPLE_PROJECT_NAME,
        extraction=extraction,
        model_used="sample-data",
    )
