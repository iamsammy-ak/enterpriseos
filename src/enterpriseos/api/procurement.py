"""Procurement routes. Purchase-order state changes are only possible through the service's workflow methods."""

from __future__ import annotations

from fastapi import APIRouter, Query
from fastapi.responses import Response

from ..core import Core
from ..permissions import Principal
from . import schemas as s
from .deps import CoreDep, UserDep, export_list, perm

router = APIRouter(prefix="/api/procurement", tags=["Procurement"])

READ = perm("procurement.read", note="Members of the Procurement department (buyers) can read as well.")
BUYER = perm("procurement.manage", "procurement.po.prepare (Procurement department only)")
SUPPLIER_COLUMNS = [("name", "Supplier"), ("category", "Category"), ("country", "Country"),
                    ("supplies", "Supplies"), ("quality_rating", "Quality rating"), ("reliability", "Reliability %"),
                    ("payment_terms", "Payment terms"), ("lead_time_days", "Lead time (days)"),
                    ("preferred", "Preferred"), ("contract_end_date", "Contract end"), ("source", "Source")]
REQUISITION_COLUMNS = [("number", "Number"), ("title", "Title"), ("requester", "Requester"),
                       ("department", "Department"), ("total", "Total"), ("status", "Status"),
                       ("created_at", "Created"), ("source", "Source")]
PO_COLUMNS = [("number", "Number"), ("title", "Title"), ("supplier", "Supplier"), ("department", "Department"),
              ("order_date", "Order date"), ("expected_date", "Expected"), ("net", "Net"), ("total", "Total"),
              ("status", "Status"), ("created_by_name", "Prepared by"), ("source", "Source")]
DELIVERY_COLUMNS = [("number", "Number"), ("supplier", "Supplier"), ("po_number", "Purchase order"),
                    ("description", "Description"), ("expected_date", "Expected"), ("actual_date", "Delivered"),
                    ("state", "State"), ("days_late", "Days late"), ("note", "Note")]
FORMAT = Query("csv", description="csv or xlsx")


@router.get("/overview", response_model=s.ProcurementOverview, openapi_extra=READ,
            summary="Counts by status, overdue deliveries, spend this quarter, contracts expiring")
def overview(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.overview(p)


@router.get("/catalog", response_model=list[s.CatalogItem], openapi_extra=perm("procurement.requisition"),
            summary="Catalogue items that can be requested")
def catalog(c: Core = CoreDep, p: Principal = UserDep) -> list[dict]:
    return c.procurement.catalog(p)


# ---------------------------------------------------------------------------------------------- suppliers
@router.get("/suppliers", response_model=s.Page[s.Supplier], openapi_extra=READ,
            summary="Supplier directory with delivery performance")
def list_suppliers(q: str | None = None, category: str | None = None, preferred: bool | None = None,
                   sort: str | None = Query(None, description="name, category, quality, reliability, country"),
                   order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                   p: Principal = UserDep) -> dict:
    return c.procurement.list_suppliers(p, q=q, category=category, preferred=preferred, sort=sort, order=order,
                                        page=page, page_size=page_size)


@router.get("/suppliers/export", openapi_extra=READ, response_class=Response,
            summary="Export suppliers as CSV or XLSX")
def export_suppliers(format: str = FORMAT, q: str | None = None, category: str | None = None, c: Core = CoreDep,
                     p: Principal = UserDep) -> Response:
    return export_list(c, p, "procurement", lambda **kw: c.procurement.list_suppliers(p, **kw), SUPPLIER_COLUMNS,
                       "suppliers", format, q=q, category=category)


@router.get("/suppliers/performance", response_model=s.SupplierPerformance, openapi_extra=READ,
            summary="Suppliers ranked from the weakest on-time delivery rate")
def supplier_performance(c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.supplier_performance(p)


@router.post("/suppliers", response_model=s.Supplier, openapi_extra=perm("procurement.manage"),
             summary="Add a supplier")
def create_supplier(body: s.SupplierIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.create_supplier(p, body.model_dump())


@router.get("/suppliers/{supplier_id}", response_model=s.Supplier,
            openapi_extra=perm("procurement.read", note="Invoice exposure only with finance.read or "
                                                        "finance.ap_po.read."),
            summary="Supplier profile: performance, open orders, deliveries, spend, invoice exposure")
def get_supplier(supplier_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.get_supplier(p, supplier_id)


# ---------------------------------------------------------------------------------------------- quotations
@router.get("/quotations", response_model=list[s.Quotation], openapi_extra=READ, summary="Quotations")
def list_quotations(supplier_id: str | None = None, status: str | None = None, item_id: str | None = None,
                    valid_only: bool = False, q: str | None = None, limit: int = 200, c: Core = CoreDep,
                    p: Principal = UserDep) -> list[dict]:
    return c.procurement.list_quotations(p, supplier_id=supplier_id, status=status, item_id=item_id,
                                         valid_only=valid_only, q=q, limit=limit)


@router.post("/quotations/compare", response_model=s.Comparison, openapi_extra=READ,
             summary="Supplier comparison: price, delivery time, quality, payment terms, reliability (weighted)")
def compare(body: s.CompareIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.compare_quotations(p, quotation_ids=body.quotation_ids, item_id=body.item_id,
                                            latest=body.latest, weights=body.weights)


@router.get("/quotations/{quotation_id}", response_model=s.Quotation, openapi_extra=READ,
            summary="One quotation with its lines")
def get_quotation(quotation_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.get_quotation(p, quotation_id)


# ---------------------------------------------------------------------------------------------- requisitions
@router.get("/requisitions", response_model=s.Page[s.Requisition],
            openapi_extra=perm("procurement.requisition (own)", "procurement.dept.read (own department)",
                               "procurement.read (all)"), summary="Purchase requisitions")
def list_requisitions(status: str | None = None, department_id: str | None = None, mine: bool = False,
                      q: str | None = None,
                      sort: str | None = Query(None, description="created_at, total, status, number, requester, "
                                                                 "department"),
                      order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                      p: Principal = UserDep) -> dict:
    return c.procurement.list_requisitions(p, status=status, department_id=department_id, mine=mine, q=q, sort=sort,
                                           order=order, page=page, page_size=page_size)


@router.get("/requisitions/export", openapi_extra=perm("procurement.requisition", "procurement.read"),
            response_class=Response, summary="Export requisitions (same scope) as CSV or XLSX")
def export_requisitions(format: str = FORMAT, status: str | None = None, department_id: str | None = None,
                        mine: bool = False, q: str | None = None, c: Core = CoreDep,
                        p: Principal = UserDep) -> Response:
    return export_list(c, p, "procurement", lambda **kw: c.procurement.list_requisitions(p, **kw),
                       REQUISITION_COLUMNS, "requisitions", format, status=status, department_id=department_id,
                       mine=mine, q=q)


@router.post("/requisitions", response_model=s.Requisition, openapi_extra=perm("procurement.requisition"),
             summary="Create a draft requisition (nothing is ordered)")
def create_requisition(body: s.RequisitionIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.create_requisition(p, body.model_dump())


@router.get("/requisitions/{requisition_id}", response_model=s.Requisition,
            openapi_extra=perm("procurement.requisition (own)", "procurement.dept.read", "procurement.read"),
            summary="One requisition with lines and approval request")
def get_requisition(requisition_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.get_requisition(p, requisition_id)


@router.post("/requisitions/{requisition_id}/submit", response_model=s.ActionOutcome,
             openapi_extra=perm("procurement.requisition", note="Requester only. Auto-approved up to the policy "
                                                                "limit, otherwise sent to the approval chain."),
             summary="Submit an own draft requisition")
def submit_requisition(requisition_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.submit_requisition(p, requisition_id)


@router.post("/requisitions/{requisition_id}/cancel", response_model=s.Requisition,
             openapi_extra=perm("procurement.requisition (requester)", "procurement.manage"),
             summary="Cancel a draft or approved requisition")
def cancel_requisition(requisition_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.cancel_requisition(p, requisition_id)


@router.post("/requisitions/{requisition_id}/order", response_model=s.ActionOutcome, openapi_extra=BUYER,
             summary="Turn an approved requisition into a draft purchase order")
def order_requisition(requisition_id: str, body: s.OrderRequisitionIn, c: Core = CoreDep,
                      p: Principal = UserDep) -> dict:
    return c.procurement.order_from_requisition(p, requisition_id, body.supplier_id, body.quotation_id)


# ---------------------------------------------------------------------------------------------- purchase orders
@router.get("/purchase-orders", response_model=s.PurchaseOrderPage,
            openapi_extra=perm("procurement.read (all)", "procurement.dept.read (own department)"),
            summary="Purchase orders")
def list_purchase_orders(status: str | None = Query(None, description="One status, or `pending` = awaiting "
                                                                      "approval, approved, issued or partially "
                                                                      "received"),
                         supplier_id: str | None = None, department_id: str | None = None,
                         period: str | None = None, q: str | None = None,
                         sort: str | None = Query(None, description="order_date, number, supplier, net, total, "
                                                                    "status, expected_date, department"),
                         order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                         p: Principal = UserDep) -> dict:
    return c.procurement.list_purchase_orders(p, status=status, supplier_id=supplier_id,
                                              department_id=department_id, period=period, q=q, sort=sort,
                                              order=order, page=page, page_size=page_size)


@router.get("/purchase-orders/export", openapi_extra=perm("procurement.read", "procurement.dept.read"),
            response_class=Response, summary="Export purchase orders (same scope) as CSV or XLSX")
def export_purchase_orders(format: str = FORMAT, status: str | None = None, supplier_id: str | None = None,
                           department_id: str | None = None, period: str | None = None, q: str | None = None,
                           c: Core = CoreDep, p: Principal = UserDep) -> Response:
    return export_list(c, p, "procurement", lambda **kw: c.procurement.list_purchase_orders(p, **kw), PO_COLUMNS,
                       "purchase-orders", format, status=status, supplier_id=supplier_id,
                       department_id=department_id, period=period, q=q)


@router.post("/purchase-orders", response_model=s.PurchaseOrder, openapi_extra=BUYER,
             summary="Create a draft purchase order (commits nothing)")
def create_purchase_order(body: s.PurchaseOrderIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.create_purchase_order(p, body.model_dump())


@router.post("/purchase-orders/from-quotation", response_model=s.ActionOutcome, openapi_extra=BUYER,
             summary="Draft (and optionally submit) a purchase order from a quotation")
def from_quotation(body: s.FromQuotationIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.order_from_quotation(p, body.quotation_id, quantity=body.quantity,
                                              department_id=body.department_id, submit=body.submit)


@router.get("/purchase-orders/{po_id}", response_model=s.PurchaseOrder,
            openapi_extra=perm("procurement.read", "procurement.dept.read (own department)"),
            summary="One purchase order with lines, deliveries and approval chain")
def get_purchase_order(po_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.get_purchase_order(p, po_id)


@router.patch("/purchase-orders/{po_id}", response_model=s.PurchaseOrder,
              openapi_extra=perm("procurement.manage", "procurement.po.prepare",
                                 note="Drafts only. The status is not editable: sending `status` is rejected."),
              summary="Edit a draft purchase order")
def update_purchase_order(po_id: str, body: s.PurchaseOrderPatch, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.update_purchase_order(p, po_id, body.model_dump(exclude_unset=True))


@router.post("/purchase-orders/{po_id}/submit", response_model=s.ActionOutcome,
             openapi_extra=perm("procurement.manage", "procurement.po.prepare",
                                note="Always creates an approval request; the requester cannot approve it."),
             summary="Submit a draft purchase order for approval")
def submit_purchase_order(po_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.submit_purchase_order(p, po_id)


@router.post("/purchase-orders/{po_id}/issue", response_model=s.ActionOutcome,
             openapi_extra=perm("procurement.manage", note="Only for a purchase order whose approval request is "
                                                           "fully approved."),
             summary="Issue an approved purchase order (recorded internally; transmission is reported honestly)")
def issue_purchase_order(po_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.issue_purchase_order(p, po_id)


@router.post("/purchase-orders/{po_id}/cancel", response_model=s.PurchaseOrder, openapi_extra=BUYER,
             summary="Cancel a draft or approved purchase order")
def cancel_purchase_order(po_id: str, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.cancel_purchase_order(p, po_id)


# ---------------------------------------------------------------------------------------------- deliveries, spend
@router.get("/deliveries", response_model=s.Page[s.Delivery], openapi_extra=READ, summary="Delivery tracking")
def list_deliveries(state: str | None = Query(None, description="overdue, delivered, delivered_late or open"),
                    supplier_id: str | None = None, po_id: str | None = None, period: str | None = None,
                    sort: str | None = Query(None, description="expected_date, supplier, actual_date, number"),
                    order: str | None = None, page: int = 1, page_size: int = 50, c: Core = CoreDep,
                    p: Principal = UserDep) -> dict:
    return c.procurement.list_deliveries(p, state=state, supplier_id=supplier_id, po_id=po_id, period=period,
                                         sort=sort, order=order, page=page, page_size=page_size)


@router.get("/deliveries/export", openapi_extra=READ, response_class=Response,
            summary="Export deliveries as CSV or XLSX")
def export_deliveries(format: str = FORMAT, state: str | None = None, supplier_id: str | None = None,
                      period: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> Response:
    return export_list(c, p, "procurement", lambda **kw: c.procurement.list_deliveries(p, **kw), DELIVERY_COLUMNS,
                       "deliveries", format, state=state, supplier_id=supplier_id, period=period)


@router.post("/deliveries/{delivery_id}/receive", response_model=s.Delivery,
             openapi_extra=perm("procurement.manage"), summary="Record that a delivery arrived")
def receive_delivery(delivery_id: str, body: s.ReceiveIn, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.receive_delivery(p, delivery_id, actual_date=body.actual_date, quality_ok=body.quality_ok,
                                          note=body.note)


@router.get("/spend", response_model=s.SpendAnalysis, openapi_extra=READ,
            summary="Committed procurement spend by category, supplier, department and month")
def spend(period: str | None = None, c: Core = CoreDep, p: Principal = UserDep) -> dict:
    return c.procurement.spend_analysis(p, period)
