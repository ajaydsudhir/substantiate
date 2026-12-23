"""Verification: interpret a query, decompose it, and check claims against evidence.

Model calls go through the gateway (`LLMClient`), never a provider SDK. Rules
that need no model (versions, numbers, contradictions) are plain functions.
"""
