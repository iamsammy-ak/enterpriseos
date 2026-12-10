"""NovaTech Solutions: the fictional demo company (names and facts shared with the sister app CompanyBrain).

Everything here is invented. The data below is static; :mod:`enterpriseos.seed.build` turns it into dated records
relative to the seed reference date.
"""

from __future__ import annotations

COMPANY = {
    "id": "novatech", "name": "NovaTech Solutions", "legal_name": "NovaTech Solutions S.p.A.",
    "industry": "Smart-building technology", "country": "IT", "city": "Turin", "currency": "EUR", "vat_rate": 22.0,
    "description": "IoT sensor hardware and a SaaS energy and occupancy platform. HQ Turin, sales office Munich, "
                   "Lisbon office opening. Fictional demo company.",
}

# (key, name, code, canon headcount)
DEPARTMENTS = [
    ("engineering", "Engineering", "ENG", 46),
    ("sales", "Sales", "SAL", 22),
    ("operations", "Operations", "OPS", 20),
    ("finance", "Finance", "FIN", 12),
    ("hr", "HR", "HR", 10),
    ("procurement", "Procurement", "PRC", 10),
]

# (name, title, department key, manager name, annual salary, years since hire, location)
PEOPLE = [
    ("Elena Marchetti", "Chief Executive Officer", "operations", None, 190000, 6.0, "Turin"),
    ("Daniel Weiss", "Chief Operating Officer", "operations", "Elena Marchetti", 160000, 5.6, "Turin"),
    ("Marco Bellini", "IT Systems Administrator", "operations", "Daniel Weiss", 58000, 4.2, "Turin"),
    ("Ingrid Larsen", "Operations Manager, Logistics & Fulfilment", "operations", "Daniel Weiss", 82000, 3.9, "Turin"),
    ("Paolo Conti", "Facilities & Quality Lead", "operations", "Daniel Weiss", 68000, 4.8, "Turin"),
    ("Sofia Ricci", "Chief Financial Officer", "finance", "Elena Marchetti", 165000, 5.4, "Turin"),
    ("Matteo Greco", "Financial Controller", "finance", "Sofia Ricci", 92000, 4.5, "Turin"),
    ("Amélie Laurent", "Accounts Payable Specialist", "finance", "Matteo Greco", 46000, 2.6, "Turin"),
    ("Jonas Keller", "FP&A Analyst", "finance", "Sofia Ricci", 62000, 2.1, "Munich"),
    ("Hannah Vogel", "Head of People", "hr", "Elena Marchetti", 125000, 5.0, "Turin"),
    ("Chiara Romano", "HR Business Partner", "hr", "Hannah Vogel", 64000, 3.3, "Turin"),
    ("Oliver Brandt", "Talent Acquisition Lead", "hr", "Hannah Vogel", 66000, 2.8, "Munich"),
    ("Marta Silva", "Payroll & Benefits Specialist", "hr", "Hannah Vogel", 52000, 3.7, "Turin"),
    ("Luca Ferraro", "Head of Procurement", "procurement", "Daniel Weiss", 120000, 4.9, "Turin"),
    ("Nadia Haddad", "Senior Buyer, Hardware & Components", "procurement", "Luca Ferraro", 68000, 3.4, "Turin"),
    ("Stefan Novak", "Procurement Analyst", "procurement", "Luca Ferraro", 54000, 2.9, "Turin"),
    ("Giulia Fontana", "Supplier Quality & Contracts Manager", "procurement", "Luca Ferraro", 74000, 4.1, "Turin"),
    ("Priya Nair", "Chief Technology Officer", "engineering", "Elena Marchetti", 165000, 5.8, "Turin"),
    ("Tom Becker", "Software Engineer", "engineering", "Alessandro Russo", 56000, 1.8, "Munich"),
    ("Alessandro Russo", "Engineering Manager, Platform", "engineering", "Priya Nair", 98000, 4.4, "Turin"),
    ("Katarzyna Nowak", "Lead Hardware Engineer", "engineering", "Priya Nair", 88000, 4.7, "Turin"),
    ("Yusuf Demir", "DevOps / Cloud Engineer", "engineering", "Alessandro Russo", 70000, 2.5, "Turin"),
    ("Emma Lindqvist", "Product Manager", "engineering", "Priya Nair", 84000, 3.1, "Turin"),
    ("Rahul Mehta", "Data Engineer", "engineering", "Alessandro Russo", 72000, 2.3, "Turin"),
    ("Lea Fischer", "QA Lead", "engineering", "Priya Nair", 76000, 3.6, "Munich"),
    ("Javier Morales", "VP Sales", "sales", "Elena Marchetti", 150000, 5.2, "Munich"),
    ("Camille Dubois", "Key Account Manager", "sales", "Javier Morales", 86000, 3.8, "Munich"),
    ("Federico Bianchi", "Sales Operations Manager", "sales", "Javier Morales", 78000, 3.2, "Turin"),
    ("Sara Lindholm", "Business Development Manager, Iberia", "sales", "Javier Morales", 80000, 1.6, "Lisbon"),
    ("Niklas Bauer", "Customer Success Manager", "sales", "Javier Morales", 70000, 2.7, "Munich"),
]

# Demo sign-in users: (name, role)
DEMO_USERS = [
    ("Marco Bellini", "administrator"),
    ("Elena Marchetti", "executive"),
    ("Sofia Ricci", "finance_manager"),
    ("Hannah Vogel", "hr_manager"),
    ("Luca Ferraro", "procurement_manager"),
    ("Javier Morales", "department_manager"),
    ("Alessandro Russo", "department_manager"),
    ("Tom Becker", "employee"),
    ("Stefan Novak", "employee"),
]

DEPARTMENT_HEADS = {
    "engineering": "Priya Nair", "sales": "Javier Morales", "operations": "Daniel Weiss", "finance": "Sofia Ricci",
    "hr": "Hannah Vogel", "procurement": "Luca Ferraro",
}

# Generated staff: titles with a salary band (min, max) per department.
STAFF_TITLES = {
    "engineering": [("Software Engineer", 48000, 62000), ("Senior Software Engineer", 64000, 78000),
                    ("Firmware Engineer", 50000, 66000), ("Hardware Engineer", 50000, 66000),
                    ("QA Engineer", 42000, 54000), ("Data Engineer", 52000, 66000),
                    ("DevOps Engineer", 54000, 68000), ("Product Designer", 46000, 60000),
                    ("Embedded Systems Engineer", 52000, 68000), ("Junior Software Engineer", 36000, 44000)],
    "sales": [("Account Executive", 50000, 66000), ("Sales Development Representative", 36000, 44000),
              ("Solutions Consultant", 56000, 70000), ("Customer Success Specialist", 42000, 52000),
              ("Marketing Specialist", 40000, 52000), ("Account Manager", 48000, 62000)],
    "operations": [("Logistics Coordinator", 36000, 44000), ("Warehouse Technician", 30000, 37000),
                   ("Field Installation Technician", 34000, 43000), ("Quality Technician", 36000, 45000),
                   ("IT Support Specialist", 36000, 46000), ("Facilities Coordinator", 33000, 41000),
                   ("Customer Support Agent", 31000, 39000)],
    "finance": [("Accountant", 42000, 54000), ("Accounts Receivable Specialist", 38000, 47000),
                ("Junior Controller", 44000, 54000), ("Treasury Analyst", 48000, 60000),
                ("Billing Specialist", 36000, 44000), ("Tax Specialist", 50000, 62000)],
    "hr": [("HR Generalist", 40000, 50000), ("Recruiter", 40000, 52000),
           ("Learning & Development Specialist", 42000, 54000), ("HR Administrator", 33000, 40000)],
    "procurement": [("Buyer", 44000, 56000), ("Junior Buyer", 34000, 42000), ("Category Specialist", 50000, 62000),
                    ("Procurement Coordinator", 36000, 45000), ("Contracts Administrator", 40000, 50000)],
}
STAFF_MANAGERS = {
    "engineering": ["Alessandro Russo", "Katarzyna Nowak", "Lea Fischer", "Emma Lindqvist", "Priya Nair"],
    "sales": ["Javier Morales", "Camille Dubois", "Federico Bianchi", "Niklas Bauer"],
    "operations": ["Ingrid Larsen", "Paolo Conti", "Daniel Weiss", "Marco Bellini"],
    "finance": ["Matteo Greco", "Sofia Ricci"],
    "hr": ["Chiara Romano", "Oliver Brandt", "Hannah Vogel"],
    "procurement": ["Luca Ferraro", "Nadia Haddad", "Giulia Fontana"],
}

FIRST_NAMES = [
    "Anna", "Luis", "Marta", "Erik", "Giorgia", "Henrik", "Ines", "Jakub", "Klara", "Lorenzo", "Mila", "Nils",
    "Olga", "Pietro", "Renata", "Simon", "Teresa", "Ugo", "Vera", "Walter", "Bianca", "Carlos", "Dana", "Emil",
    "Francesca", "Gustav", "Helena", "Ivan", "Julia", "Kasper", "Laura", "Mattias", "Noemi", "Oskar", "Paula",
    "Rafael", "Silvia", "Tobias", "Valentina", "Wim", "Alba", "Bruno", "Clara", "Davide", "Elisa", "Fabian",
    "Greta", "Hugo", "Irene", "Jan", "Karin", "Leon", "Marina", "Nicolas", "Petra", "Roberto", "Sanne", "Tiago",
    "Ursula", "Viktor", "Zofia", "Andrea", "Beatriz", "Cedric", "Daria", "Enzo", "Flora", "Gabriel", "Hanna",
]
LAST_NAMES = [
    "Albrecht", "Barros", "Caruso", "Dekker", "Esposito", "Falk", "Gallo", "Hartmann", "Ivanov", "Jansen",
    "Kowalski", "Lombardi", "Moretti", "Nunes", "Olsen", "Pereira", "Quaranta", "Rinaldi", "Santos", "Thalberg",
    "Urban", "Vasquez", "Wagner", "Zanetti", "Andersson", "Bertolini", "Costa", "Duarte", "Eriksen", "Fabbri",
    "Gruber", "Horvat", "Iglesias", "Jung", "Kraus", "Leclerc", "Marini", "Novotny", "Orlando", "Pavlov",
    "Reiter", "Sorensen", "Testa", "Ulrich", "Vidal", "Winkler", "Zielinski", "Amato", "Blom", "Colombo",
]

# (key, name, country, city, category, supplies, quality 1-5, reliability %, terms days, lead days, defect %,
#  preferred, notes)
SUPPLIERS = [
    ("helvetia", "Helvetia Components AG", "CH", "Zurich", "components", "Sensor PCB assemblies", 4.8, 97.0, 45, 28,
     0.6, 1, "Primary PCB supplier under the master supply agreement (payment terms Net 45). Chosen over Baltic "
             "Circuit Works for quality and lead time."),
    ("baltic", "Baltic Circuit Works OÜ", "EE", "Tallinn", "components", "PCB manufacturing", 3.4, 84.0, 30, 42,
     3.1, 0, "Rejected alternative PCB supplier: 8% cheaper per unit, but a 3.1% defect rate in the pilot batch and "
             "a 6-week lead time."),
    ("nordlicht", "Nordlicht Cloud GmbH", "DE", "Frankfurt", "cloud", "Cloud hosting (Frankfurt region)", 4.6, 99.0,
     30, 1, None, 1, "Cloud Migration target platform; EU data residency."),
    ("meridian", "Meridian Logistics S.r.l.", "IT", "Milan", "logistics", "Freight and warehousing", 3.1, 71.0, 30, 6,
     None, 0, "Framework agreement expiring soon. Several late deliveries; invoices on hold pending the dispute."),
    ("aurum", "Aurum Office Supply S.p.A.", "IT", "Bologna", "office", "Office equipment, monitors, furniture", 4.0,
     91.0, 30, 9, None, 0, "Office equipment and furniture."),
    ("vertex", "Vertex IT Distribution B.V.", "NL", "Eindhoven", "hardware", "Laptops, monitors, IT hardware", 4.5,
     95.0, 30, 6, None, 1, "Preferred IT hardware supplier."),
    ("lumen", "Lumen Workspace Ltd", "IE", "Dublin", "hardware", "Monitors and peripherals", 4.2, 93.0, 45, 12, None,
     0, "Monitors and peripherals."),
    ("castellan", "Castellan Talent Partners Lda", "PT", "Lisbon", "recruitment", "Recruitment agency", 4.1, 92.0, 30,
     None, None, 0, "Agency used for the Lisbon hires; fees pushed recruitment spend over the quarterly budget."),
    ("sentinel", "Sentinel Security Services GmbH", "AT", "Vienna", "professional_services",
     "Security audits, penetration tests", 4.7, 96.0, 30, None, None, 0, "ISO 27001 audit partner."),
    ("orbis", "Orbis Packaging Sp. z o.o.", "PL", "Poznan", "components", "Packaging materials", 4.4, 98.0, 30, 8,
     None, 0, "Reliable; no issues."),
    ("tessera", "Tessera Digital S.r.l.", "IT", "Padua", "hardware", "Laptops and workstations", 3.9, 88.0, 30, 10,
     None, 0, "Regional IT reseller."),
    ("kestrel", "Kestrel Systemhaus GmbH", "DE", "Stuttgart", "hardware", "Laptops, servers, networking", 4.1, 90.0,
     14, 14, None, 0, "IT systems house."),
    ("arcadia", "Arcadia Office Interiors S.p.A.", "IT", "Verona", "office", "Office furniture and fit-out", 3.8,
     86.0, 30, 21, None, 0, "Office fit-out for the Lisbon and Turin sites."),
    ("fjordline", "Fjordline Freight AS", "NO", "Oslo", "logistics", "Nordic freight forwarding", 4.3, 94.0, 30, 5,
     None, 0, "Alternative freight forwarder under evaluation."),
    ("quercus", "Quercus Facility Services S.r.l.", "IT", "Turin", "facilities", "Facility management and cleaning",
     4.0, 95.0, 30, None, None, 0, "Turin HQ facility services."),
    ("polaris", "Polaris Test Labs Oy", "FI", "Tampere", "professional_services", "Hardware certification testing",
     4.5, 92.0, 30, 20, None, 0, "Certification testing for sensor hardware."),
    ("mistral", "Mistral Print & Media SARL", "FR", "Lyon", "marketing", "Print, trade-fair materials", 3.9, 89.0, 30,
     7, None, 0, "Marketing collateral."),
    ("cobalt", "Cobalt Training Institute Ltd", "IE", "Cork", "training", "Technical and compliance training", 4.2,
     93.0, 30, None, None, 0, "Training provider."),
]

# (key, sku, name, category, unit, typical price, keywords)
CATALOG = [
    ("monitor", "IT-MON-27", "27-inch monitor", "hardware", "unit", 229.0, "monitor monitors screen screens display"),
    ("laptop", "IT-LAP-14", "Business laptop 14-inch", "hardware", "unit", 1240.0, "laptop laptops notebook notebooks"),
    ("dock", "IT-DOCK-01", "USB-C docking station", "hardware", "unit", 139.0, "docking station dock docks"),
    ("chair", "OF-CHAIR-01", "Ergonomic office chair", "office", "unit", 310.0, "chair chairs office chair seating"),
    ("desk", "OF-DESK-01", "Height-adjustable desk", "office", "unit", 520.0, "desk desks table"),
    ("headset", "IT-HEAD-01", "Wireless headset", "hardware", "unit", 89.0, "headset headsets headphones"),
    ("keyboard", "IT-KEY-01", "Keyboard and mouse set", "hardware", "set", 54.0, "keyboard keyboards mouse mice"),
    ("phone", "IT-PHN-01", "Smartphone", "hardware", "unit", 610.0, "smartphone smartphones phone phones mobile"),
    ("pcb", "CP-PCB-S3", "Sensor PCB assembly S3", "components", "unit", 18.4, "pcb pcbs sensor pcb board boards"),
    ("enclosure", "CP-ENC-S3", "Sensor enclosure S3", "components", "unit", 4.2, "enclosure enclosures housing"),
    ("gateway", "CP-GW-02", "IoT gateway module", "components", "unit", 64.0, "gateway gateways module"),
    ("packaging", "PK-BOX-S3", "Sensor retail packaging", "components", "unit", 0.9, "packaging box boxes carton"),
    ("server", "IT-SRV-01", "Rack server", "hardware", "unit", 4800.0, "server servers rack"),
    ("whiteboard", "OF-WB-01", "Whiteboard 180x120", "office", "unit", 145.0, "whiteboard whiteboards"),
]

# (key, name, country, city, industry, account manager, revenue weight)
CUSTOMERS = [
    ("alpine", "Alpine Retail Group", "AT", "Innsbruck", "Retail", "Camille Dubois", 18.0),
    ("rheinland", "Rheinland Facilities GmbH", "DE", "Cologne", "Facility management", "Niklas Bauer", 10.5),
    ("porto", "Porto Urban Development", "PT", "Porto", "Real estate", "Sara Lindholm", 7.5),
    ("ligure", "Ligure Hospitals Network", "IT", "Genoa", "Healthcare", "Camille Dubois", 9.0),
    ("nordhaus", "NordHaus Property AB", "SE", "Gothenburg", "Real estate", "Niklas Bauer", 8.0),
    ("verdi", "Campus Verdi Foundation", "IT", "Parma", "Education", "Federico Bianchi", 4.5),
    ("trident", "Trident Logistics Parks", "NL", "Rotterdam", "Logistics", "Niklas Bauer", 8.5),
    ("solara", "Solara Hotels", "ES", "Valencia", "Hospitality", "Sara Lindholm", 6.5),
    ("emilia", "Emilia Food Cooperative", "IT", "Modena", "Food", "Federico Bianchi", 4.0),
    ("balticharbor", "Baltic Harbor Offices", "LV", "Riga", "Real estate", "Niklas Bauer", 5.0),
    ("danube", "Danube Science Park", "AT", "Linz", "Research", "Camille Dubois", 6.0),
    ("iberia", "Iberia Retail Partners", "ES", "Madrid", "Retail", "Sara Lindholm", 5.5),
    ("lakeside", "Lakeside Clinics Group", "CH", "Lucerne", "Healthcare", "Camille Dubois", 4.0),
    ("atlas", "Atlas Coworking", "DE", "Berlin", "Coworking", "Federico Bianchi", 3.0),
]

# (key, code, name, department, lead, sponsor, status, start offset days, end offset days, forecast offset days,
#  budget, cost ratio, last update days ago, description, last update note)
PROJECTS = [
    ("alpha", "PRJ-ALPHA", "Project Alpha", "engineering", "Emma Lindqvist", "Priya Nair", "in_progress", -210, 120,
     120, 620000, 0.58, 3, "Next-generation sensor hub. Hardware validation phase; depends on Helvetia PCBs.",
     "Hardware validation on track; second PCB batch from Helvetia accepted."),
    ("cloud", "PRJ-CLOUD", "Cloud Migration", "engineering", "Alessandro Russo", "Priya Nair", "in_progress", -150,
     125, 125, 480000, 0.46, 2, "Phased migration to Nordlicht Cloud (Frankfurt, EU data residency) in three waves "
     "over nine months. Wave 1 done, wave 2 in progress.", "Wave 2: 14 of 23 services migrated."),
    ("expansion", "PRJ-EUEXP", "European Expansion", "sales", "Sara Lindholm", "Javier Morales", "in_progress", -120,
     150, 150, 350000, 0.41, 5, "Open the Lisbon office, hire six people, then grow DACH.",
     "Lisbon lease signed; four of six hires made through Castellan Talent Partners."),
    ("sap", "PRJ-SAPPR", "SAP Procurement Implementation", "procurement", "Stefan Novak", "Luca Ferraro",
     "completed", -520, -260, -250, 280000, 1.04, 250, "Completed last year. Lessons learned: supplier master-data "
     "cleansing took twice the plan; approval workflow design was the critical path.", "Project closed."),
    ("alpine_rollout", "PRJ-ALPRO", "Alpine Retail Rollout", "sales", "Niklas Bauer", "Camille Dubois",
     "in_progress", -160, -6, 15, 410000, 0.83, 4, "Sensor rollout across 140 Alpine Retail Group stores.",
     "Delayed about three weeks by late Meridian Logistics deliveries."),
    ("iso", "PRJ-ISO27", "ISO 27001 Certification", "operations", "Paolo Conti", "Daniel Weiss", "in_progress", -130,
     75, 75, 120000, 0.52, 6, "Certification project; external audit with Sentinel Security Services.",
     "Stage 1 audit with Sentinel Security scheduled."),
    ("onboarding", "PRJ-ONBRD", "Onboarding Revamp", "hr", "Chiara Romano", "Hannah Vogel", "in_progress", -75, 60,
     60, 45000, 0.44, 7, "Redesign the first 90 days for new joiners.", "New checklist piloted with October joiners."),
    ("warehouse", "PRJ-WHAUT", "Warehouse Automation Pilot", "operations", "Ingrid Larsen", "Daniel Weiss",
     "in_progress", -170, 20, 55, 190000, 0.37, 48, "Pilot of automated picking in the Turin warehouse.",
     "Vendor shortlist prepared; awaiting decision."),
    ("data", "PRJ-DATA2", "Data Platform v2", "engineering", "Rahul Mehta", "Priya Nair", "in_progress", -140, 45, 45,
     260000, 1.06, 3, "New ingestion and analytics platform for sensor data.", "Slightly over budget on storage."),
    ("close", "PRJ-CLOSE", "Finance Close Automation", "finance", "Matteo Greco", "Sofia Ricci", "in_progress", -90,
     80, 80, 85000, 0.39, 8, "Bring month-end close from nine working days to five.",
     "Reconciliation rules automated for bank and AP."),
    ("crm", "PRJ-CRMUP", "CRM Data Quality Sprint", "sales", "Federico Bianchi", "Javier Morales", "in_progress", -40,
     35, 35, 30000, 0.35, 9, "Clean account and contact data ahead of renewals.", "Duplicate accounts merged."),
    ("firmware", "PRJ-FW41", "Sensor Firmware 4.1", "engineering", "Katarzyna Nowak", "Priya Nair", "in_progress",
     -60, 40, 40, 95000, 0.5, 5, "Firmware release with improved battery life.", "Beta firmware on 200 devices."),
    ("supplier_portal", "PRJ-SUPPO", "Supplier Portal Pilot", "procurement", "Giulia Fontana", "Luca Ferraro",
     "planned", 20, 140, 140, 60000, 0.0, 12, "Self-service portal for supplier documents.", "Kick-off planned."),
    ("lisbon_office", "PRJ-LISFO", "Lisbon Office Fit-out", "operations", "Paolo Conti", "Daniel Weiss",
     "in_progress", -45, 30, 30, 140000, 0.48, 6, "Furniture, network and access control for the Lisbon office.",
     "Furniture order placed with Arcadia Office Interiors."),
]

TASK_TITLES = {
    "engineering": ["Design review", "Implement telemetry endpoint", "Write integration tests", "Migrate service",
                    "Load test", "Fix flaky build", "Update API documentation", "Security review", "Refactor ingest",
                    "Prototype firmware change", "Validate PCB batch", "Set up monitoring dashboards"],
    "sales": ["Prepare site survey", "Schedule store installations", "Customer steering call", "Update rollout plan",
              "Draft renewal proposal", "Confirm delivery windows", "Collect acceptance sign-off",
              "Prepare pricing scenario", "Onboard local partner", "Qualify regional leads"],
    "operations": ["Supplier workshop", "Draft procedure", "Internal audit", "Risk assessment", "Warehouse layout",
                   "Evaluate picking vendors", "Asset inventory", "Access-control rollout", "Update business "
                   "continuity plan", "Train team leads"],
    "finance": ["Map reconciliation rules", "Automate accruals", "Document close checklist", "Test bank feed",
                "Review intercompany entries", "Define close calendar"],
    "hr": ["Interview new joiners", "Draft 30-60-90 plan", "Record welcome sessions", "Buddy programme guide",
           "Survey managers", "Update handbook"],
    "procurement": ["Cleanse supplier master data", "Design approval workflow", "Train buyers", "Define portal scope",
                    "Collect supplier documents", "Draft evaluation criteria"],
}

OPENINGS = [
    ("Account Executive, Iberia", "sales", "Lisbon", 2, "Sara Lindholm", -70),
    ("Field Installation Technician, Lisbon", "operations", "Lisbon", 2, "Ingrid Larsen", -62),
    ("Office Coordinator, Lisbon", "operations", "Lisbon", 1, "Paolo Conti", -55),
    ("Senior Firmware Engineer", "engineering", "Turin", 1, "Katarzyna Nowak", -48),
    ("Solutions Consultant, DACH", "sales", "Munich", 1, "Javier Morales", -30),
    ("Accounts Receivable Specialist", "finance", "Turin", 1, "Matteo Greco", -21),
]

EXPENSE_MERCHANTS = {
    "travel": ["Intercity rail", "Regional rail", "Airport taxi", "City hotel", "Car rental"],
    "meals": ["Client lunch", "Team dinner", "Conference catering"],
    "software": ["Developer tools subscription", "Design tool licence", "Survey tool"],
    "training": ["Online course", "Certification exam", "Conference ticket"],
    "office": ["Stationery", "Printer supplies", "Small equipment"],
    "marketing": ["Trade-fair stand materials", "Customer event", "Printed brochures"],
    "recruitment": ["Job board listing", "Candidate travel", "Assessment tool"],
}
