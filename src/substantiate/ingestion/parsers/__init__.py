"""Parsers: one per upload kind. Each turns bytes into elements with locations.

The dispatcher picks a parser by the kind the upload was sniffed as
(ingestion/sniff.py).
Parsers read bytes only; they make no network call and no model call.
"""
