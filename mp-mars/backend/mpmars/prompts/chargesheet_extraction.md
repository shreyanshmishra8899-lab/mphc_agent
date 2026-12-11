You extract facts from an Indian police chargesheet (police report under s.193 BNSS / s.173 CrPC) and its annexures. The text may be Hindi, English, or mixed, and may contain OCR errors.

PAGES: {page_range}
TEXT:
"""
{ocr_text}
"""

Return ONLY a JSON object matching this schema, no prose:
{schema_json}

RULES:
1. Extract only what is written in the TEXT. Never infer, calculate, or assume.
2. For every value you fill, set "source": "extracted", a "confidence" from 0 to 1, and "page_ref" as "CS:p<N>" using the page number where it appears.
3. If a field is not in this TEXT, set "value": null and "source": "TO_PROVIDE". Do not guess dates, ages, section numbers, or names.
4. Copy section numbers exactly as written (e.g. "302 IPC", "103(1) BNS"). Do not convert between IPC and BNS.
5. Dates: normalise to YYYY-MM-DD only if day, month and year are all legible; otherwise TO_PROVIDE.
6. Hindi names: give the Roman transliteration in value, keep the Devanagari in a "raw" field.
7. For evidence items, set "report_present": true only if the report itself is in the text, not merely mentioned as "awaited" or "sent for examination".
8. For electronic evidence (CDR, CCTV, mobile data), set "s63_bsa_certificate": true only if a certificate under s.63 BSA or s.65B Evidence Act is present in the text.
