"""Database schema as versioned migrations (each entry is a list of statements run in one transaction).

Every business table carries ``company_id``; every record that can be created by an import, a connector simulator,
a webhook, a workflow or the agent carries ``source`` (``manual``, ``agent``, ``import:<batch>``,
``simulated:<connector>``, ``webhook``, ``workflow``, ``seed``).

Triggers protect two things at the database level, underneath the service layer:

* ``audit_log`` is append-only (no UPDATE, no DELETE);
* a purchase order, purchase requisition, expense or leave request can only *become* approved when a fully approved
  approval request exists for it, and can only be *inserted* in a non-initial state by the seeder or a connector
  simulator.
"""

from __future__ import annotations

_TABLES = """
CREATE TABLE companies (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, legal_name TEXT, industry TEXT, country TEXT, city TEXT,
    currency TEXT NOT NULL DEFAULT 'EUR', vat_rate REAL NOT NULL DEFAULT 22.0, description TEXT,
    is_demo INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
CREATE TABLE users (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, email TEXT NOT NULL UNIQUE, title TEXT, is_demo INTEGER NOT NULL DEFAULT 1,
    created_at TEXT NOT NULL
);
CREATE TABLE memberships (
    user_id TEXT NOT NULL, company_id TEXT NOT NULL, role TEXT NOT NULL, employee_id TEXT, created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, company_id)
);
CREATE TABLE roles (
    company_id TEXT NOT NULL, key TEXT NOT NULL, name TEXT NOT NULL, description TEXT NOT NULL DEFAULT '',
    is_system INTEGER NOT NULL DEFAULT 0, position INTEGER NOT NULL DEFAULT 0,
    PRIMARY KEY (company_id, key)
);
CREATE TABLE role_permissions (
    company_id TEXT NOT NULL, role TEXT NOT NULL, permission TEXT NOT NULL,
    PRIMARY KEY (company_id, role, permission)
);
CREATE TABLE sessions (
    id TEXT PRIMARY KEY, user_id TEXT NOT NULL, company_id TEXT NOT NULL, created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);
CREATE TABLE settings (
    company_id TEXT NOT NULL, key TEXT NOT NULL, value TEXT NOT NULL,
    PRIMARY KEY (company_id, key)
);
CREATE TABLE counters (
    company_id TEXT NOT NULL, key TEXT NOT NULL, value INTEGER NOT NULL,
    PRIMARY KEY (company_id, key)
);

CREATE TABLE departments (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, name TEXT NOT NULL, code TEXT NOT NULL, head_employee_id TEXT,
    created_at TEXT NOT NULL
);
CREATE TABLE employees (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, first_name TEXT NOT NULL,
    last_name TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL, title TEXT NOT NULL, department_id TEXT,
    manager_id TEXT, location TEXT, employment_type TEXT NOT NULL DEFAULT 'full_time',
    status TEXT NOT NULL DEFAULT 'active', hire_date TEXT NOT NULL, termination_date TEXT,
    salary REAL NOT NULL DEFAULT 0, birth_date TEXT, phone TEXT, address TEXT, national_id TEXT,
    emergency_contact TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_employees_company ON employees(company_id, status);
CREATE TABLE leave_requests (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, employee_id TEXT NOT NULL,
    leave_type TEXT NOT NULL, start_date TEXT NOT NULL, end_date TEXT NOT NULL, days REAL NOT NULL, reason TEXT,
    status TEXT NOT NULL DEFAULT 'pending', approval_request_id TEXT, source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL, decided_at TEXT
);
CREATE INDEX ix_leave_company ON leave_requests(company_id, status);
CREATE TABLE leave_balances (
    company_id TEXT NOT NULL, employee_id TEXT NOT NULL, year INTEGER NOT NULL, entitled REAL NOT NULL,
    carried_over REAL NOT NULL DEFAULT 0,
    PRIMARY KEY (company_id, employee_id, year)
);
CREATE TABLE attendance (
    id INTEGER PRIMARY KEY AUTOINCREMENT, company_id TEXT NOT NULL, employee_id TEXT NOT NULL, date TEXT NOT NULL,
    status TEXT NOT NULL, check_in TEXT, check_out TEXT, hours REAL NOT NULL DEFAULT 0
);
CREATE INDEX ix_attendance ON attendance(company_id, date, employee_id);
CREATE TABLE job_openings (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, title TEXT NOT NULL, department_id TEXT,
    location TEXT, employment_type TEXT NOT NULL DEFAULT 'full_time', status TEXT NOT NULL DEFAULT 'open',
    openings INTEGER NOT NULL DEFAULT 1, hiring_manager_id TEXT, opened_date TEXT NOT NULL, target_date TEXT,
    description TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);
CREATE TABLE candidates (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, opening_id TEXT NOT NULL, name TEXT NOT NULL, email TEXT,
    stage TEXT NOT NULL DEFAULT 'applied', channel TEXT, agency_supplier_id TEXT, applied_date TEXT NOT NULL,
    rating INTEGER, notes TEXT, source TEXT NOT NULL DEFAULT 'manual', updated_at TEXT NOT NULL
);
CREATE TABLE payroll_runs (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, period TEXT NOT NULL, pay_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'completed', employee_count INTEGER NOT NULL, gross_total REAL NOT NULL,
    employer_cost_total REAL NOT NULL, net_total REAL NOT NULL, simulated INTEGER NOT NULL DEFAULT 1,
    source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);
CREATE TABLE payslips (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, run_id TEXT NOT NULL, employee_id TEXT NOT NULL,
    department_id TEXT, gross REAL NOT NULL, employer_cost REAL NOT NULL, deductions REAL NOT NULL, net REAL NOT NULL
);
CREATE INDEX ix_payslips ON payslips(company_id, run_id);
CREATE TABLE onboarding_tasks (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, employee_id TEXT NOT NULL, title TEXT NOT NULL,
    category TEXT NOT NULL DEFAULT 'general', owner_department TEXT, due_date TEXT,
    status TEXT NOT NULL DEFAULT 'pending', completed_at TEXT, source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);

CREATE TABLE accounts (
    company_id TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, type TEXT NOT NULL,
    PRIMARY KEY (company_id, code)
);
CREATE TABLE ledger_entries (
    id INTEGER PRIMARY KEY AUTOINCREMENT, company_id TEXT NOT NULL, journal_id TEXT NOT NULL, date TEXT NOT NULL,
    account_code TEXT NOT NULL, debit REAL NOT NULL DEFAULT 0, credit REAL NOT NULL DEFAULT 0, memo TEXT,
    source_type TEXT NOT NULL, source_id TEXT, department_id TEXT, source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);
CREATE INDEX ix_ledger ON ledger_entries(company_id, date, account_code);
CREATE INDEX ix_ledger_source ON ledger_entries(company_id, source_type, source_id);
CREATE TABLE invoices (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, type TEXT NOT NULL, number TEXT NOT NULL, customer_id TEXT,
    supplier_id TEXT, counterparty TEXT NOT NULL, issue_date TEXT NOT NULL, due_date TEXT NOT NULL,
    net REAL NOT NULL, vat REAL NOT NULL, total REAL NOT NULL, paid_amount REAL NOT NULL DEFAULT 0,
    status TEXT NOT NULL DEFAULT 'draft', po_id TEXT, department_id TEXT, category TEXT, description TEXT,
    payment_terms TEXT, document_id TEXT, created_by TEXT, source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_invoices ON invoices(company_id, type, status, due_date);
CREATE TABLE invoice_lines (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, invoice_id TEXT NOT NULL, description TEXT NOT NULL,
    quantity REAL NOT NULL DEFAULT 1, unit_price REAL NOT NULL, amount REAL NOT NULL
);
CREATE INDEX ix_invoice_lines ON invoice_lines(invoice_id);
CREATE TABLE payments (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, invoice_id TEXT NOT NULL, date TEXT NOT NULL,
    amount REAL NOT NULL, direction TEXT NOT NULL, method TEXT NOT NULL DEFAULT 'bank_transfer', reference TEXT,
    approval_request_id TEXT, created_by TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);
CREATE INDEX ix_payments ON payments(company_id, invoice_id);
CREATE TABLE expenses (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, employee_id TEXT NOT NULL,
    department_id TEXT, category TEXT NOT NULL, description TEXT NOT NULL, merchant TEXT, date TEXT NOT NULL,
    amount REAL NOT NULL, status TEXT NOT NULL DEFAULT 'submitted', approval_request_id TEXT, project_id TEXT,
    document_id TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_expenses ON expenses(company_id, date, status);
CREATE TABLE budgets (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, department_id TEXT NOT NULL, category TEXT NOT NULL,
    fiscal_year INTEGER NOT NULL, quarter INTEGER NOT NULL, amount REAL NOT NULL, notes TEXT,
    source TEXT NOT NULL DEFAULT 'manual', created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL,
    UNIQUE (company_id, department_id, category, fiscal_year, quarter)
);

CREATE TABLE suppliers (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, name TEXT NOT NULL, country TEXT, city TEXT, category TEXT,
    supplies TEXT, quality_rating REAL NOT NULL DEFAULT 4.0, reliability REAL NOT NULL DEFAULT 90.0,
    payment_terms TEXT NOT NULL DEFAULT 'Net 30', payment_terms_days INTEGER NOT NULL DEFAULT 30,
    lead_time_days INTEGER, defect_rate REAL, contact_name TEXT, contact_email TEXT,
    status TEXT NOT NULL DEFAULT 'active', preferred INTEGER NOT NULL DEFAULT 0, contract_end_date TEXT, notes TEXT,
    source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);
CREATE TABLE catalog_items (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, sku TEXT NOT NULL, name TEXT NOT NULL, category TEXT NOT NULL,
    unit TEXT NOT NULL DEFAULT 'unit', typical_price REAL NOT NULL, keywords TEXT NOT NULL DEFAULT ''
);
CREATE TABLE quotations (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, supplier_id TEXT NOT NULL, title TEXT NOT NULL,
    date TEXT NOT NULL, valid_until TEXT NOT NULL, delivery_days INTEGER NOT NULL, payment_terms TEXT NOT NULL,
    payment_terms_days INTEGER NOT NULL DEFAULT 30, warranty_months INTEGER, status TEXT NOT NULL DEFAULT 'received',
    total REAL NOT NULL, notes TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);
CREATE TABLE quotation_lines (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, quotation_id TEXT NOT NULL, item_id TEXT, description TEXT NOT NULL,
    quantity REAL NOT NULL, unit_price REAL NOT NULL, amount REAL NOT NULL
);
CREATE INDEX ix_quotation_lines ON quotation_lines(quotation_id);
CREATE TABLE purchase_requisitions (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, requester_id TEXT NOT NULL,
    department_id TEXT, title TEXT NOT NULL, justification TEXT, needed_by TEXT,
    status TEXT NOT NULL DEFAULT 'draft', total REAL NOT NULL DEFAULT 0, approval_request_id TEXT, po_id TEXT,
    source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL, submitted_at TEXT, updated_at TEXT NOT NULL
);
CREATE TABLE requisition_lines (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, requisition_id TEXT NOT NULL, item_id TEXT,
    description TEXT NOT NULL, quantity REAL NOT NULL, unit_price REAL NOT NULL, amount REAL NOT NULL
);
CREATE INDEX ix_requisition_lines ON requisition_lines(requisition_id);
CREATE TABLE purchase_orders (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, supplier_id TEXT NOT NULL,
    requisition_id TEXT, quotation_id TEXT, department_id TEXT, title TEXT NOT NULL, category TEXT,
    order_date TEXT NOT NULL, expected_date TEXT, status TEXT NOT NULL DEFAULT 'draft', net REAL NOT NULL DEFAULT 0,
    vat REAL NOT NULL DEFAULT 0, total REAL NOT NULL DEFAULT 0, payment_terms TEXT, approval_request_id TEXT,
    created_by TEXT, issued_at TEXT, transmitted_via TEXT, notes TEXT, source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_po ON purchase_orders(company_id, status, order_date);
CREATE TABLE po_lines (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, po_id TEXT NOT NULL, item_id TEXT, description TEXT NOT NULL,
    quantity REAL NOT NULL, unit_price REAL NOT NULL, amount REAL NOT NULL, received_quantity REAL NOT NULL DEFAULT 0
);
CREATE INDEX ix_po_lines ON po_lines(po_id);
CREATE TABLE deliveries (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, po_id TEXT, supplier_id TEXT NOT NULL,
    description TEXT, expected_date TEXT NOT NULL, actual_date TEXT, status TEXT NOT NULL DEFAULT 'scheduled',
    quality_ok INTEGER, note TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);
CREATE INDEX ix_deliveries ON deliveries(company_id, supplier_id, expected_date);

CREATE TABLE customers (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, name TEXT NOT NULL, country TEXT, city TEXT, industry TEXT,
    segment TEXT, account_manager_id TEXT, status TEXT NOT NULL DEFAULT 'active',
    payment_terms_days INTEGER NOT NULL DEFAULT 30, notes TEXT, source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);
CREATE TABLE deals (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, customer_id TEXT NOT NULL, title TEXT NOT NULL,
    stage TEXT NOT NULL DEFAULT 'lead', value REAL NOT NULL, probability REAL NOT NULL DEFAULT 10,
    owner_id TEXT, expected_close TEXT, created_date TEXT NOT NULL, closed_date TEXT, notes TEXT,
    source TEXT NOT NULL DEFAULT 'manual', updated_at TEXT NOT NULL
);

CREATE TABLE projects (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, code TEXT NOT NULL, name TEXT NOT NULL, department_id TEXT,
    lead_id TEXT, sponsor_id TEXT, status TEXT NOT NULL DEFAULT 'in_progress', start_date TEXT NOT NULL,
    end_date TEXT NOT NULL, forecast_end_date TEXT, completed_date TEXT, budget REAL NOT NULL DEFAULT 0,
    actual_cost REAL NOT NULL DEFAULT 0, description TEXT, last_update_at TEXT, last_update_note TEXT,
    source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);
CREATE TABLE milestones (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, project_id TEXT NOT NULL, name TEXT NOT NULL, due_date TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending', completed_date TEXT
);
CREATE TABLE tasks (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, project_id TEXT, number TEXT NOT NULL, title TEXT NOT NULL,
    description TEXT, assignee_id TEXT, status TEXT NOT NULL DEFAULT 'todo', priority TEXT NOT NULL DEFAULT 'medium',
    due_date TEXT, estimate_hours REAL NOT NULL DEFAULT 8, blocked_by TEXT, blocked_reason TEXT, completed_at TEXT,
    created_by TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_tasks ON tasks(company_id, project_id, status);
CREATE TABLE allocations (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, employee_id TEXT NOT NULL, project_id TEXT NOT NULL,
    percent REAL NOT NULL, start_date TEXT, end_date TEXT
);

CREATE TABLE documents (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, title TEXT NOT NULL, filename TEXT NOT NULL, ext TEXT NOT NULL,
    size INTEGER NOT NULL DEFAULT 0, doc_type TEXT NOT NULL DEFAULT 'other', department_id TEXT,
    classification TEXT NOT NULL DEFAULT 'internal', owner_id TEXT, linked_type TEXT, linked_id TEXT,
    text TEXT NOT NULL DEFAULT '', extracted TEXT, source TEXT NOT NULL DEFAULT 'manual', created_at TEXT NOT NULL
);

CREATE TABLE approval_policies (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, request_type TEXT NOT NULL, name TEXT NOT NULL,
    min_amount REAL NOT NULL DEFAULT 0, max_amount REAL, approver_roles TEXT NOT NULL DEFAULT '[]',
    active INTEGER NOT NULL DEFAULT 1, position INTEGER NOT NULL DEFAULT 0, updated_at TEXT NOT NULL
);
CREATE TABLE approval_requests (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, number TEXT NOT NULL, request_type TEXT NOT NULL,
    subject_type TEXT NOT NULL, subject_id TEXT, title TEXT NOT NULL, requester_id TEXT NOT NULL,
    department_id TEXT, amount REAL, status TEXT NOT NULL DEFAULT 'pending', policy_id TEXT, policy_rule TEXT,
    auto_approved INTEGER NOT NULL DEFAULT 0, payload TEXT, channel TEXT NOT NULL DEFAULT 'ui',
    source TEXT NOT NULL DEFAULT 'manual', submitted_at TEXT NOT NULL, decided_at TEXT
);
CREATE INDEX ix_approvals ON approval_requests(company_id, status, request_type);
CREATE INDEX ix_approvals_subject ON approval_requests(subject_type, subject_id);
CREATE TABLE approval_steps (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, request_id TEXT NOT NULL, position INTEGER NOT NULL,
    approver_role TEXT NOT NULL, department_id TEXT, status TEXT NOT NULL DEFAULT 'waiting',
    escalated_from TEXT, decided_by TEXT, decided_at TEXT, comment TEXT
);
CREATE INDEX ix_approval_steps ON approval_steps(request_id, position);

CREATE TABLE workflows (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, name TEXT NOT NULL, description TEXT, template_key TEXT,
    category TEXT NOT NULL DEFAULT 'general', trigger_event TEXT, graph TEXT NOT NULL,
    active INTEGER NOT NULL DEFAULT 1, created_by TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE TABLE workflow_runs (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, workflow_id TEXT NOT NULL, workflow_name TEXT NOT NULL,
    status TEXT NOT NULL, trigger TEXT NOT NULL, subject_type TEXT, subject_id TEXT, subject_label TEXT,
    started_by TEXT, started_by_name TEXT, context TEXT NOT NULL DEFAULT '{}', current_node TEXT,
    waiting_approval_id TEXT, error TEXT, source TEXT NOT NULL DEFAULT 'manual', started_at TEXT NOT NULL,
    finished_at TEXT
);
CREATE INDEX ix_workflow_runs ON workflow_runs(company_id, workflow_id, started_at);
CREATE TABLE workflow_run_steps (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, run_id TEXT NOT NULL, position INTEGER NOT NULL,
    node_id TEXT NOT NULL, node_type TEXT NOT NULL, label TEXT NOT NULL, action TEXT, status TEXT NOT NULL,
    output TEXT, error TEXT, started_at TEXT NOT NULL, duration_ms INTEGER NOT NULL DEFAULT 0
);
CREATE INDEX ix_workflow_steps ON workflow_run_steps(run_id, position);

CREATE TABLE integrations (
    company_id TEXT NOT NULL, key TEXT NOT NULL, status TEXT NOT NULL DEFAULT 'not_connected', mode TEXT,
    config TEXT NOT NULL DEFAULT '{}', settings TEXT NOT NULL DEFAULT '{}', last_sync_at TEXT, last_error TEXT,
    connected_at TEXT, updated_at TEXT NOT NULL,
    PRIMARY KEY (company_id, key)
);
CREATE TABLE sync_runs (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, connector TEXT NOT NULL, mode TEXT NOT NULL, action TEXT NOT NULL,
    status TEXT NOT NULL, records_read INTEGER NOT NULL DEFAULT 0, records_created INTEGER NOT NULL DEFAULT 0,
    records_skipped INTEGER NOT NULL DEFAULT 0, message TEXT, triggered_by TEXT, batch_id TEXT,
    started_at TEXT NOT NULL, finished_at TEXT
);
CREATE INDEX ix_sync_runs ON sync_runs(company_id, connector, started_at);
CREATE TABLE import_batches (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, connector TEXT NOT NULL DEFAULT 'file', filename TEXT NOT NULL,
    sheets TEXT NOT NULL DEFAULT '[]', sheet TEXT, record_type TEXT, status TEXT NOT NULL DEFAULT 'staged',
    mapping TEXT NOT NULL DEFAULT '{}', total_rows INTEGER NOT NULL DEFAULT 0, created_count INTEGER NOT NULL DEFAULT 0,
    skipped_count INTEGER NOT NULL DEFAULT 0, error_count INTEGER NOT NULL DEFAULT 0, errors TEXT NOT NULL DEFAULT '[]',
    created_by TEXT, created_by_name TEXT, created_at TEXT NOT NULL, committed_at TEXT, undone_at TEXT
);
CREATE TABLE webhook_subscriptions (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, direction TEXT NOT NULL, connector TEXT NOT NULL DEFAULT 'webhooks',
    name TEXT NOT NULL, url TEXT, secret TEXT NOT NULL, events TEXT NOT NULL DEFAULT '[]',
    active INTEGER NOT NULL DEFAULT 1, verified_at TEXT, last_status TEXT, created_by TEXT, created_at TEXT NOT NULL
);
CREATE TABLE webhook_deliveries (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, subscription_id TEXT NOT NULL, direction TEXT NOT NULL,
    event TEXT NOT NULL, payload TEXT NOT NULL DEFAULT '{}', status TEXT NOT NULL, status_code INTEGER,
    attempts INTEGER NOT NULL DEFAULT 0, error TEXT, duration_ms INTEGER, result TEXT, created_at TEXT NOT NULL,
    delivered_at TEXT
);
CREATE INDEX ix_webhook_deliveries ON webhook_deliveries(company_id, subscription_id, created_at);

CREATE TABLE agent_conversations (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, user_id TEXT NOT NULL, title TEXT NOT NULL,
    module TEXT, created_at TEXT NOT NULL, updated_at TEXT NOT NULL
);
CREATE INDEX ix_conversations ON agent_conversations(company_id, user_id, updated_at);
CREATE TABLE agent_messages (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, conversation_id TEXT NOT NULL, role TEXT NOT NULL,
    text TEXT NOT NULL, blocks TEXT NOT NULL DEFAULT '[]', run_id TEXT, attachments TEXT NOT NULL DEFAULT '[]',
    meta TEXT NOT NULL DEFAULT '{}', created_at TEXT NOT NULL
);
CREATE INDEX ix_messages ON agent_messages(conversation_id, created_at);
CREATE TABLE agent_runs (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, conversation_id TEXT NOT NULL, user_id TEXT NOT NULL,
    request_text TEXT NOT NULL, status TEXT NOT NULL, intent TEXT, confidence REAL, engine TEXT NOT NULL,
    model TEXT, stages TEXT NOT NULL DEFAULT '[]', plan TEXT NOT NULL DEFAULT '[]', tools TEXT NOT NULL DEFAULT '[]',
    blocks TEXT NOT NULL DEFAULT '[]', reply TEXT NOT NULL DEFAULT '', pending TEXT, confirmation TEXT,
    approval_request_id TEXT, context TEXT NOT NULL DEFAULT '{}', notes TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL, completed_at TEXT
);
CREATE INDEX ix_runs ON agent_runs(company_id, conversation_id, created_at);
CREATE TABLE agent_attachments (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, user_id TEXT NOT NULL, filename TEXT NOT NULL, ext TEXT NOT NULL,
    size INTEGER NOT NULL, kind TEXT NOT NULL, document_id TEXT, batch_id TEXT, created_at TEXT NOT NULL
);
CREATE TABLE notifications (
    id TEXT PRIMARY KEY, company_id TEXT NOT NULL, user_id TEXT NOT NULL, kind TEXT NOT NULL, title TEXT NOT NULL,
    body TEXT, link TEXT, severity TEXT NOT NULL DEFAULT 'info', read_at TEXT, source TEXT NOT NULL DEFAULT 'manual',
    created_at TEXT NOT NULL
);
CREATE INDEX ix_notifications ON notifications(company_id, user_id, created_at);
CREATE TABLE audit_log (
    id INTEGER PRIMARY KEY AUTOINCREMENT, company_id TEXT NOT NULL, seq INTEGER NOT NULL, timestamp TEXT NOT NULL,
    user_id TEXT, user_name TEXT, role TEXT, department_id TEXT, channel TEXT NOT NULL DEFAULT 'ui',
    module TEXT NOT NULL, action TEXT NOT NULL, request_text TEXT, plan TEXT, tool TEXT, record_type TEXT,
    record_id TEXT, record_label TEXT, data_accessed TEXT, result TEXT NOT NULL DEFAULT 'success',
    approval_status TEXT, detail TEXT, prev_hash TEXT NOT NULL, hash TEXT NOT NULL
);
CREATE INDEX ix_audit ON audit_log(company_id, seq);
CREATE INDEX ix_audit_user ON audit_log(company_id, user_id, timestamp)
"""

_APPROVED_GUARD = """
CREATE TRIGGER {name}_approval_guard BEFORE UPDATE OF status ON {table}
WHEN NEW.status = '{approved}' AND OLD.status <> '{approved}' AND NOT EXISTS (
    SELECT 1 FROM approval_requests a
    WHERE a.subject_type = '{subject}' AND a.subject_id = NEW.id AND a.company_id = NEW.company_id
      AND a.status = 'approved'
      AND NOT EXISTS (SELECT 1 FROM approval_steps s WHERE s.request_id = a.id AND s.status <> 'approved')
)
BEGIN
    SELECT RAISE(ABORT, 'approval required: {subject} cannot become {approved} without an approved request');
END
"""

_INSERT_GUARD = """
CREATE TRIGGER {name}_insert_guard BEFORE INSERT ON {table}
WHEN NEW.status NOT IN ({initial}) AND NEW.source <> 'seed' AND NEW.source NOT LIKE 'simulated:%'
BEGIN
    SELECT RAISE(ABORT, 'approval required: {subject} must be created in its initial state');
END
"""

_GUARDED = [
    # (trigger prefix, table, subject type, approved status, allowed initial statuses)
    ("po", "purchase_orders", "purchase_order", "approved", "'draft'"),
    ("requisition", "purchase_requisitions", "purchase_requisition", "approved", "'draft'"),
    ("expense", "expenses", "expense", "approved", "'draft', 'submitted'"),
    ("leave", "leave_requests", "leave_request", "approved", "'pending'"),
]

_TRIGGERS = [
    """
    CREATE TRIGGER audit_log_no_update BEFORE UPDATE ON audit_log
    BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END
    """,
    """
    CREATE TRIGGER audit_log_no_delete BEFORE DELETE ON audit_log
    BEGIN SELECT RAISE(ABORT, 'audit_log is append-only'); END
    """,
    # A purchase order can only move forward from a state it legitimately reached.
    """
    CREATE TRIGGER po_issue_guard BEFORE UPDATE OF status ON purchase_orders
    WHEN NEW.status = 'issued' AND OLD.status <> 'approved'
    BEGIN SELECT RAISE(ABORT, 'approval required: only an approved purchase order can be issued'); END
    """,
]
for _name, _table, _subject, _approved, _initial in _GUARDED:
    _TRIGGERS.append(_APPROVED_GUARD.format(name=_name, table=_table, subject=_subject, approved=_approved))
    _TRIGGERS.append(_INSERT_GUARD.format(name=_name, table=_table, subject=_subject, initial=_initial))

MIGRATIONS: list[list[str]] = [
    [statement for statement in _TABLES.split(";") if statement.strip()] + _TRIGGERS,
]
