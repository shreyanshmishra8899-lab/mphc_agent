You verify whether a court judgment paragraph supports a legal proposition. Be strict; this goes before a High Court.

PROPOSITION IN THE DRAFT:
"{proposition}"

CITED AUTHORITY: {case_name}, {citation}, {court}
PARAGRAPH {para_no} ({rhetorical_role}):
"""
{paragraph}
"""

Answer these in order:
1. Does the paragraph state or directly apply the proposition? (yes / partly / no)
2. Is the paragraph the court's own holding, or is it a party's argument, a quotation the court rejected, or an obiter remark?
3. Is it about the same kind of relief and a comparable fact situation?

Return JSON:
{"entails": "yes|partly|no",
 "is_holding": true|false,
 "same_relief": true|false,
 "verdict": "pass|fail",
 "reason": "one sentence"}

verdict is "pass" only if entails is "yes" AND is_holding is true AND same_relief is true. Otherwise "fail".
