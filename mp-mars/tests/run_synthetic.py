"""Run the full graph on a synthetic chargesheet (no PDF/OCR) and print the result."""
import json, sys
from mpmars.graph import get_graph

PAGES = {
 "1": "IN THE COURT OF CHIEF JUDICIAL MAGISTRATE, JABALPUR. CHARGESHEET No. 112/2024. Police Station Gorakhpur, District Jabalpur. FIR No. 245/2024 dated 12-08-2024. Sections: 420, 406, 34 IPC. Date of arrest of accused: 14-08-2024. Accused: Rakesh Kumar Sharma s/o Mohan Sharma, r/o 12 Napier Town, Jabalpur.",
 "2": "Brief facts: Complainant Suresh Patel alleges that accused Rakesh Sharma and co-accused Anil Verma induced him to invest Rs. 4,50,000 in a fake property scheme and did not return the money. Accused were arrested on 14-08-2024 and produced before the Magistrate. Chargesheet filed on 10-11-2024. Witnesses: 7. Documents seized: bank statements, sale agreement (unregistered), mobile phone of the accused.",
 "3": "Evidence: Bank statements of complainant (page 14), sale agreement (page 16), mobile phone CDR and WhatsApp chats (electronic record, no certificate filed). Co-accused Anil Verma absconding. Accused is in judicial custody since 14-08-2024.",
}
ANSWERS = {"fir_number":"245/2024","date_of_fir":"2024-08-12","police_station":"Gorakhpur","district":"Jabalpur","applicant_name":"Rakesh Kumar Sharma","applicant_address":"12 Napier Town, Jabalpur","applicant_permanent_residence":"12 Napier Town, Jabalpur","date_of_arrest":"2024-08-14","custody_status":"In judicial custody since 14-08-2024","chargesheet_filed_status":"Filed on 10-11-2024","complainant_name":"Suresh Patel","sections_charged":"420, 406, 34 IPC",
           "applicant_age": "34", "prior_applications": "none", "co_accused_bail_status": "none filed",
           "criminal_antecedents": "none", "grounds_emphasis": "parity; delay in trial; false implication",
           "undertakings": "will surrender passport; will attend trial", "personal_hardship": "sole earning member of family"}

state = {"case_id": "synthetic01", "bench": "Jabalpur", "registration": "M.Cr.C.",
         "max_retrieval_iterations": 1, "max_draft_retries": 1, "page_texts": PAGES, "status": "created"}
g = get_graph()
for i in range(5):
    state = dict(g.invoke(state, config={"recursion_limit": 60}))
    print("status:", state.get("status"), "awaiting:", state.get("awaiting_advocate"), "error:", state.get("error"), flush=True)
    if state.get("awaiting_advocate"):
        state["advocate_answers"] = {**(state.get("advocate_answers") or {}), **ANSWERS}
        state["awaiting_advocate"] = False
    else:
        break
print(json.dumps({k: state.get(k) for k in ("status","petition_type","final_document_path","final_docx_path","error")}, indent=1))
print(json.dumps(state.get("defect_checks"), indent=1)[:3000])
