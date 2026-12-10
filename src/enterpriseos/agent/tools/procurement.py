"""Procurement tools: quotations and their comparison, requisitions, purchase orders, suppliers, deliveries, spend."""

from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

from ...errors import Conflict, Invalid
from ...services.procurement import ISSUE_NOTE, PO_OPEN
from ..schemas import (
    Preview,
    ToolContext,
    ToolResult,
    approval_block,
    chart,
    col,
    fld,
    kpi,
    kpis,
    notice,
    record,
    table,
)
from .common import approval_preview, eur, link, plural, who_decides
from .registry import NoArgs, tool


def _reads(core: Any, p: Any) -> bool:
    return core.procurement.reads_all(p)


def _buyer(core: Any, p: Any) -> bool:
    return core.procurement.is_buyer(p)


LINE_COLUMNS = [col("description", "Item"), col("quantity", "Quantity", "number"),
                col("unit_price", "Unit price", "currency"), col("amount", "Amount", "currency")]


# ---------------------------------------------------------------------------------------------- quotations
class CompareQuotations(BaseModel):
    item_id: str | None = Field(None, description="Catalogue item; default: the item of the latest quotation")
    latest: int = Field(3, description="How many of the most recent quotations to compare")
    quotation_ids: list[str] | None = None


@tool("procurement.compare_quotations", title="Compare supplier quotations", args=CompareQuotations,
      permissions=("procurement.read",), allowed_if=_reads,
      description="Compares quotations on price, delivery time, quality rating, payment terms and supplier "
                  "reliability with a weighted score, and recommends one with the reasons.",
      plan=("Identify the procurement module.", "Find the latest quotations for the item.",
            "Score price, delivery time, quality, payment terms and reliability.",
            "Rank the suppliers and state the reasons."),
      link="/procurement/quotations",
      examples=("Compare our three latest supplier quotations.", "Which monitor quotation is best?",
                "Compare the laptop quotes"))
def compare_quotations(ctx: ToolContext, args: CompareQuotations) -> ToolResult:
    data = ctx.core.procurement.compare_quotations(ctx.p, quotation_ids=args.quotation_ids, item_id=args.item_id,
                                                   latest=args.latest)
    best = data["recommendation"]
    rows = [{"rank": i["rank"], "supplier": i["name"], "quotation": i["number"], **i["values"],
             "score": i["total_score"]} for i in data["items"]]
    blocks = [
        {"type": "comparison", "title": data["title"], "criteria": data["criteria"], "items": data["items"],
         "weights": data["weights"], "recommendation": best, "price_basis": data["price_basis"],
         "note": data["note"], "link": "/procurement/quotations?view=compare"},
        table("Quotations compared", [col("rank", "Rank", "number"), col("supplier", "Supplier"),
                                      col("quotation", "Quotation"), col("price", "Price", "currency"),
                                      col("delivery_days", "Delivery", "days"),
                                      col("quality_rating", "Quality", "number"),
                                      col("payment_terms_days", "Payment terms", "days"),
                                      col("reliability", "Reliability", "percent"),
                                      col("score", "Score", "number")], rows, link="/procurement/quotations")]
    winner = data["items"][0]
    summary = (f"I compared {len(data['items'])} quotations{' for ' + data['item']['name'] if data['item'] else ''}. "
               f"{best['name']} scores highest with {best['total_score']:g} out of 100 "
               f"({eur(winner['values']['price'])} per {data['price_basis'].split()[0]}, delivery in "
               f"{winner['values']['delivery_days']:g} days).")
    cheapest = min(data["items"], key=lambda i: i["values"]["price"])
    if cheapest["id"] != winner["id"]:
        summary += (f" {cheapest['name']} is cheaper at {eur(cheapest['values']['price'])} but scores "
                    f"{cheapest['total_score']:g}.")
    return ToolResult(summary, blocks, data={"recommended": best["quotation_id"], "count": len(data["items"])},
                      accessed={"quotations": len(data["items"]), "suppliers": len(data["items"])},
                      suggestions=[f"Create a purchase order from {best['number']}"])


class ListQuotations(BaseModel):
    supplier_id: str | None = None
    item_id: str | None = None
    valid_only: bool = False


@tool("procurement.list_quotations", title="List quotations", args=ListQuotations,
      permissions=("procurement.read",), allowed_if=_reads, description="Quotations by supplier or item.",
      plan=("Read the quotations with the filters.",), link="/procurement/quotations",
      examples=("Show quotations from Vertex IT", "List valid quotations", "What quotes do we have for laptops?"))
def list_quotations(ctx: ToolContext, args: ListQuotations) -> ToolResult:
    rows = ctx.core.procurement.list_quotations(ctx.p, supplier_id=args.supplier_id, item_id=args.item_id,
                                                valid_only=args.valid_only)
    valid = sum(1 for r in rows if r["valid"])
    blocks = [kpis([kpi("Quotations", len(rows)), kpi("Still valid", valid)]),
              table("Quotations", [col("number", "Number"), col("supplier", "Supplier"), col("title", "For"),
                                   col("date", "Date", "date"), col("valid_until", "Valid until", "date"),
                                   col("total", "Total", "currency"), col("delivery_days", "Delivery", "days"),
                                   col("status", "Status", "status")], rows, total_rows=len(rows),
                    link=link("/procurement/quotations", supplier_id=args.supplier_id, item_id=args.item_id))]
    return ToolResult(f"{plural(len(rows), 'quotation')} found, {valid} still valid.", blocks,
                      data={"count": len(rows)}, accessed={"quotations": len(rows)})


# ---------------------------------------------------------------------------------------------- requisitions
class CreateRequisition(BaseModel):
    item_id: str = Field(description="Catalogue item to request")
    quantity: float = Field(description="How many")
    justification: str | None = None


def _preview_requisition(ctx: ToolContext, args: CreateRequisition) -> Preview:
    item = ctx.core.db.one("SELECT * FROM catalog_items WHERE id = ? AND company_id = ?",
                           (args.item_id, ctx.p.company_id))
    if item is None:
        raise Invalid("Unknown catalogue item.")
    total = round(args.quantity * item["typical_price"], 2)
    return Preview(title="Create a draft purchase requisition",
                   summary=f"Draft a requisition for {args.quantity:g} x {item['name']}.",
                   fields=[fld("Item", item["name"]), fld("Quantity", args.quantity, "number"),
                           fld("Catalogue price", item["typical_price"], "currency"),
                           fld("Estimated total", total, "currency"), fld("Requester", ctx.p.name)],
                   args=args.model_dump(),
                   approval=approval_preview(ctx, "purchase_requisition", total, ctx.p.department_id))


@tool("procurement.create_requisition", title="Create a purchase requisition", args=CreateRequisition, risk="low",
      permissions=("procurement.requisition",),
      description="Creates a draft purchase requisition for a catalogue item for the caller. A draft orders "
                  "nothing; submitting it is a separate step.",
      plan=("Identify the procurement module.", "Find the catalogue item and its price.",
            "Calculate the estimated value.", "Check which approval the requisition will need.",
            "Create the draft requisition.", "Re-read the record to verify.", "Record the operation."),
      link="/procurement/requisitions", preview=_preview_requisition,
      examples=("Create a purchase requisition for 20 monitors.", "I need 3 office chairs",
                "Raise a requisition for 5 laptops for the new joiners"))
def create_requisition(ctx: ToolContext, args: CreateRequisition) -> ToolResult:
    req = ctx.core.procurement.create_requisition(ctx.p, {
        "lines": [{"item_id": args.item_id, "quantity": args.quantity}], "justification": args.justification})
    chain = approval_preview(ctx, "purchase_requisition", req["total"], req["department_id"])
    blocks = [record(f"Requisition {req['number']}", "purchase_requisition", req["id"],
                     [fld("Requester", req["requester"]), fld("Department", req["department"]),
                      fld("Total (catalogue prices)", req["total"], "currency")], number=req["number"],
                     status=req["status"], link=f"/procurement/requisitions/{req['id']}"),
              table("Lines", LINE_COLUMNS, req["lines"], totals={"amount": req["total"]})]
    line = req["lines"][0]
    summary = (f"Draft requisition {req['number']} was created: {line['quantity']:g} x {line['description']} at "
               f"{eur(line['unit_price'])} each, {eur(req['total'])} in total at catalogue prices. It is a draft: "
               "nothing has been ordered or submitted. ")
    summary += ("When you submit it, the policy approves it automatically." if chain["auto_approved"]
                else f"When you submit it: {chain['note']}")
    return ToolResult(summary, blocks, status="drafted",
                      records=[{"type": "purchase_requisition", "id": req["id"], "label": req["number"],
                                "expect": {"status": "draft", "total": req["total"],
                                           "requester_id": ctx.p.employee_id}}],
                      data={"number": req["number"]}, accessed={"purchase_requisitions": 1, "catalog_items": 1},
                      suggestions=[f"Submit {req['number']} for approval"])


class RequisitionRef(BaseModel):
    number: str = Field(description="Requisition number, e.g. PR-2026-0044")


def _preview_submit_requisition(ctx: ToolContext, args: RequisitionRef) -> Preview:
    req = ctx.core.procurement.get_requisition(ctx.p, args.number)
    return Preview(title=f"Submit requisition {req['number']}",
                   summary=f"Submit {req['number']} ({req['title']}, {eur(req['total'])}) for approval.",
                   fields=[fld("Requisition", req["number"]), fld("Title", req["title"]),
                           fld("Total", req["total"], "currency"), fld("Current status", req["status"])],
                   args={"number": req["number"]},
                   lines=table("Lines", LINE_COLUMNS, req["lines"], totals={"amount": req["total"]}),
                   approval=approval_preview(ctx, "purchase_requisition", req["total"], req["department_id"],
                                             req["requester_id"]))


@tool("procurement.submit_requisition", title="Submit a requisition", args=RequisitionRef, risk="medium",
      permissions=("procurement.requisition",),
      description="Submits an own draft requisition. The policy approves small ones automatically; the others go "
                  "to the department manager.",
      plan=("Find the requisition.", "Check the approval policy for its value.", "Show it for confirmation.",
            "Submit it.", "Re-read the record to verify."),
      link="/procurement/requisitions", preview=_preview_submit_requisition,
      examples=("Submit PR-2026-0044 for approval", "Send my requisition PR-2026-0045 for approval"))
def submit_requisition(ctx: ToolContext, args: RequisitionRef) -> ToolResult:
    result = ctx.core.procurement.submit_requisition(ctx.p, args.number)
    req, approval = result["record"], result["approval"]
    blocks = [record(f"Requisition {req['number']}", "purchase_requisition", req["id"],
                     [fld("Title", req["title"]), fld("Total", req["total"], "currency")], number=req["number"],
                     status=req["status"], link=f"/procurement/requisitions/{req['id']}"), approval_block(approval)]
    return ToolResult(result["message"], blocks, status=result["outcome"], approval=approval,
                      records=[{"type": "purchase_requisition", "id": req["id"], "label": req["number"],
                                "expect": {"status": req["status"]}}], accessed={"purchase_requisitions": 1})


class ListRequisitions(BaseModel):
    status: str | None = Field(None, description="draft, pending_approval, approved, rejected, converted, cancelled")
    mine: bool = False


@tool("procurement.list_requisitions", title="List purchase requisitions", args=ListRequisitions,
      permissions=("procurement.requisition", "procurement.read"),
      description="Purchase requisitions the caller may see (own, own department, or all for procurement).",
      plan=("Read requisitions within your scope.",), link="/procurement/requisitions",
      examples=("Show my requisitions", "Which purchase requests are waiting for approval?",
                "List approved requisitions"))
def list_requisitions(ctx: ToolContext, args: ListRequisitions) -> ToolResult:
    result = ctx.core.procurement.list_requisitions(ctx.p, status=args.status, mine=args.mine, page_size=500)
    total = round(sum(r["total"] for r in result["items"]), 2)
    blocks = [kpis([kpi("Requisitions", result["total"]), kpi("Value", total, "currency")]),
              table("Requisitions", [col("number", "Number"), col("title", "Title"), col("requester", "Requester"),
                                     col("department", "Department"), col("total", "Total", "currency"),
                                     col("status", "Status", "status")], result["items"],
                    total_rows=result["total"], totals={"total": total},
                    link=link("/procurement/requisitions", status=args.status, mine=args.mine))]
    label = f"{args.status.replace('_', ' ')} " if args.status else ""
    return ToolResult(f"{plural(result['total'], f'{label}requisition')}, {eur(total)} in total.", blocks,
                      data={"count": result["total"]}, accessed={"purchase_requisitions": result["total"]})


# ---------------------------------------------------------------------------------------------- purchase orders
class ListOrders(BaseModel):
    status: str | None = Field("pending", description="pending (= not yet completed), draft, pending_approval, "
                                                      "approved, issued, partially_received, received, rejected, "
                                                      "cancelled")
    supplier_id: str | None = None
    period: str | None = None


def _verify_orders(ctx: ToolContext, args: ListOrders, result: ToolResult) -> list[dict[str, Any]]:
    if args.period or not ctx.core.procurement.reads_all(ctx.p):
        return []
    where, params = ["company_id = ?"], [ctx.p.company_id]
    if args.status == "pending":
        where.append("status IN (" + ", ".join(repr(s) for s in PO_OPEN) + ")")
    elif args.status:
        where.append("status = ?")
        params.append(args.status)
    if args.supplier_id:
        where.append("supplier_id = ?")
        params.append(args.supplier_id)
    row = ctx.core.db.one(f"SELECT COUNT(*) AS n, COALESCE(SUM(net), 0) AS net FROM purchase_orders WHERE "
                          f"{' AND '.join(where)}", params) or {}
    return [{"check": "purchase orders recounted", "expected": result.data["count"], "actual": row.get("n"),
             "ok": row.get("n") == result.data["count"]},
            {"check": "net value recomputed", "expected": result.data["net"], "actual": round(row.get("net", 0), 2),
             "ok": abs(row.get("net", 0) - result.data["net"]) < 0.01}]


@tool("procurement.list_purchase_orders", title="List purchase orders", args=ListOrders,
      permissions=("procurement.read", "procurement.dept.read"),
      allowed_if=lambda core, p: core.procurement.reads_all(p) or p.can("procurement.dept.read"),
      description="Purchase orders by status. 'pending' means not yet completed: awaiting approval, approved, "
                  "issued or partially received.",
      plan=("Identify the procurement module.", "Filter purchase orders by status.", "Total their net value.",
            "Verify the count and value with a second query."),
      link="/procurement/purchase-orders", verify=_verify_orders,
      examples=("Show all pending purchase orders.", "Which purchase orders are awaiting approval?",
                "List open POs for Vertex IT"))
def list_purchase_orders(ctx: ToolContext, args: ListOrders) -> ToolResult:
    result = ctx.core.procurement.list_purchase_orders(ctx.p, status=args.status, supplier_id=args.supplier_id,
                                                       period=args.period, page_size=500)
    by_status = {r["status"]: r["count"] for r in result["by_status"]}
    labels = {"pending_approval": "awaiting approval", "approved": "approved and not yet issued",
              "issued": "issued and awaiting delivery", "partially_received": "partially received"}
    order = ["pending_approval", "approved", "issued", "partially_received"]
    by_status = dict(sorted(by_status.items(), key=lambda kv: order.index(kv[0]) if kv[0] in order else 9))
    items = [kpi("Purchase orders", result["total"]), kpi("Net value", result["totals"]["net"], "currency")]
    items += [kpi(labels.get(s, s.replace("_", " ")).capitalize(), n) for s, n in by_status.items()]
    blocks = [kpis(items),
              table("Purchase orders", [col("number", "Number"), col("title", "Title"), col("supplier", "Supplier"),
                                        col("order_date", "Ordered", "date"), col("net", "Net", "currency"),
                                        col("status", "Status", "status"), col("expected_date", "Expected", "date")],
                    result["items"], total_rows=result["total"], totals={"net": result["totals"]["net"]},
                    link=link("/procurement/purchase-orders", status=args.status, supplier_id=args.supplier_id))]
    label = "pending " if args.status == "pending" else f"{(args.status or '').replace('_', ' ')} ".lstrip()
    summary = f"{plural(result['total'], f'{label}purchase order')}, {eur(result['totals']['net'])} net"
    if args.status == "pending" and by_status:
        summary += ": " + "; ".join(f"{n} {labels.get(s, s)}" for s, n in by_status.items())
    return ToolResult(summary + ".", blocks, data={"count": result["total"], "net": result["totals"]["net"]},
                      accessed={"purchase_orders": result["total"]})


class CreateOrder(BaseModel):
    item_id: str | None = Field(None, description="Catalogue item to order")
    quantity: float | None = Field(None, description="How many")
    quotation_id: str | None = Field(None, description="Quotation to order from (id or number)")
    requisition_id: str | None = Field(None, description="Approved requisition to order (id or number)")
    supplier_id: str | None = Field(None, description="Supplier, when no quotation is used")
    unit_price: float | None = None
    department_id: str | None = None


def _resolve_order(ctx: ToolContext, args: CreateOrder) -> dict[str, Any]:
    """Decide supplier, lines and prices for a purchase order request (the values the preview shows)."""
    procurement = ctx.core.procurement
    if not procurement.is_buyer(ctx.p):
        raise procurement.deny(ctx.p, "procurement.po.prepare",
                               "Only the Procurement department can prepare purchase orders. You can raise a "
                               "purchase requisition instead.", action="procurement.po.create")
    basis: list[str] = []
    quote = None
    if args.requisition_id:
        req = procurement.get_requisition(ctx.p, args.requisition_id)
        if req["status"] != "approved":
            raise Conflict(f"{req['number']} is {req['status'].replace('_', ' ')}; only an approved requisition can "
                           "be ordered.")
        item_id = next((line["item_id"] for line in req["lines"] if line["item_id"]), None)
        if args.quotation_id:
            quote = procurement.get_quotation(ctx.p, args.quotation_id)
        else:
            quote = procurement.best_quotation(ctx.p, item_id) if item_id and not args.supplier_id else None
        supplier_id = quote["supplier_id"] if quote else args.supplier_id
        if not supplier_id:
            raise Conflict(f"There is no valid quotation for {req['title']}; name the supplier to order from.")
        prices = {line["item_id"]: line["unit_price"] for line in (quote["lines"] if quote else [])}
        lines = [{"item_id": line["item_id"], "description": line["description"], "quantity": line["quantity"],
                  "unit_price": prices.get(line["item_id"], line["unit_price"])} for line in req["lines"]]
        basis.append(f"Requisition {req['number']} (approved)")
        resolved = {"requisition_id": req["id"], "supplier_id": supplier_id, "department_id": req["department_id"],
                    "quotation_id": quote["id"] if quote else None}
    else:
        if args.quotation_id:
            quote = procurement.get_quotation(ctx.p, args.quotation_id)
            if not quote["valid"]:
                raise Conflict(f"{quote['number']} is no longer valid (valid until {quote['valid_until']}).")
        elif args.item_id and not args.supplier_id:
            quote = procurement.best_quotation(ctx.p, args.item_id)
            if quote is None:
                raise Conflict("There is no valid quotation for this item. Request quotations first, or name the "
                               "supplier and I will use the catalogue price.")
        if quote:
            quantity = args.quantity if args.quantity and len(quote["lines"]) == 1 else None
            lines = [{"item_id": line["item_id"], "description": line["description"],
                      "quantity": quantity or line["quantity"], "unit_price": line["unit_price"]}
                     for line in quote["lines"]]
            resolved = {"quotation_id": quote["id"], "supplier_id": quote["supplier_id"],
                        "department_id": args.department_id or ctx.p.department_id}
        else:
            if not (args.item_id and args.quantity and args.supplier_id):
                raise Invalid("Say what to order and how many, or which quotation or requisition to order from.")
            item = ctx.core.db.one("SELECT * FROM catalog_items WHERE id = ? AND company_id = ?",
                                   (args.item_id, ctx.p.company_id))
            if item is None:
                raise Invalid("Unknown catalogue item.")
            price = args.unit_price if args.unit_price is not None else item["typical_price"]
            lines = [{"item_id": item["id"], "description": item["name"], "quantity": args.quantity,
                      "unit_price": price}]
            basis.append("Catalogue price (no quotation used)")
            resolved = {"supplier_id": args.supplier_id, "quotation_id": None,
                        "department_id": args.department_id or ctx.p.department_id}
    if quote:
        comparison = quote.get("comparison")
        if comparison:
            others = len(comparison["items"]) - 1
            basis.append(f"Quotation {quote['number']}: best of {others + 1} valid quotations "
                         f"(score {comparison['recommendation']['total_score']:g} out of 100)")
        else:
            basis.append(f"Quotation {quote['number']} (valid until {quote['valid_until']})")
    supplier = ctx.core.db.one("SELECT id, name, payment_terms, preferred FROM suppliers WHERE id = ? "
                               "AND company_id = ?", (resolved["supplier_id"], ctx.p.company_id))
    if supplier is None:
        raise Invalid("Unknown supplier.")
    for line in lines:
        line["amount"] = round(line["quantity"] * line["unit_price"], 2)
    net = round(sum(line["amount"] for line in lines), 2)
    rate = ctx.core.db.scalar("SELECT vat_rate FROM companies WHERE id = ?", (ctx.p.company_id,), 22.0)
    return {**resolved, "lines": lines, "net": net, "vat": round(net * rate / 100, 2),
            "total": round(net * (1 + rate / 100), 2), "supplier": supplier, "quote": quote, "basis": basis}


def _preview_order(ctx: ToolContext, args: CreateOrder) -> Preview:
    plan = _resolve_order(ctx, args)
    approval = approval_preview(ctx, "purchase_order", plan["net"], plan["department_id"])
    quote = plan["quote"]
    fields = [fld("Supplier", plan["supplier"]["name"]), fld("Basis", "; ".join(plan["basis"])),
              fld("Net value", plan["net"], "currency"), fld("VAT", plan["vat"], "currency"),
              fld("Total", plan["total"], "currency"),
              fld("Payment terms", quote["payment_terms"] if quote else plan["supplier"]["payment_terms"]),
              fld("Prepared by", ctx.p.name)]
    if quote:
        fields.insert(2, fld("Delivery", f"{quote['delivery_days']} days from order"))
    bound = {"supplier_id": plan["supplier_id"], "quotation_id": plan["quotation_id"],
             "requisition_id": plan.get("requisition_id"), "department_id": plan["department_id"],
             "item_id": plan["lines"][0]["item_id"] if len(plan["lines"]) == 1 else None,
             "quantity": plan["lines"][0]["quantity"] if len(plan["lines"]) == 1 else None,
             "unit_price": plan["lines"][0]["unit_price"] if len(plan["lines"]) == 1 else None}
    return Preview(
        title="Create a purchase order",
        summary=f"Create a purchase order for {plan['supplier']['name']}, {eur(plan['net'])} net, and submit it for "
                "approval.",
        fields=fields, args=bound, approval=approval,
        lines=table("Order lines", LINE_COLUMNS, plan["lines"], totals={"amount": plan["net"]}),
        warnings=["A purchase order is never issued to the supplier before it is approved."])


@tool("procurement.create_purchase_order", title="Create a purchase order", args=CreateOrder, risk="high",
      permissions=("procurement.manage", "procurement.po.prepare"), allowed_if=_buyer,
      description="Prepares a purchase order from the best valid quotation for an item, from a named quotation, or "
                  "from an approved requisition, and submits it for approval. It is never issued before approval.",
      plan=("Identify the procurement department.", "Find approved suppliers.", "Retrieve the selected quotation.",
            "Calculate purchase value.", "Check the user's approval authority.", "Prepare the purchase order.",
            "Request approval if required.", "Execute the authorized action.", "Record the operation."),
      link="/procurement/purchase-orders", preview=_preview_order,
      examples=("Create a purchase order for 10 laptops.", "Draft a PO from quotation QUO-2026-0037",
                "Order the approved requisition PR-2026-0038 from Vertex IT"))
def create_purchase_order(ctx: ToolContext, args: CreateOrder) -> ToolResult:
    plan = _resolve_order(ctx, args)
    procurement = ctx.core.procurement
    with ctx.core.db.transaction():
        po = procurement.create_purchase_order(ctx.p, {
            "supplier_id": plan["supplier_id"], "quotation_id": plan["quotation_id"],
            "requisition_id": plan.get("requisition_id"), "department_id": plan["department_id"],
            "lines": [{k: line[k] for k in ("item_id", "description", "quantity", "unit_price")}
                      for line in plan["lines"]],
            "delivery_days": plan["quote"]["delivery_days"] if plan["quote"] else None,
            "payment_terms": plan["quote"]["payment_terms"] if plan["quote"] else None})
        if plan.get("requisition_id"):
            ctx.core.db.update("purchase_requisitions", plan["requisition_id"],
                               {"status": "converted", "po_id": po["id"]})
        result = procurement.submit_purchase_order(ctx.p, po["id"])
    po, approval = result["record"], result["approval"]
    blocks = [record(f"Purchase order {po['number']}", "purchase_order", po["id"],
                     [fld("Supplier", po["supplier"]), fld("Net", po["net"], "currency"),
                      fld("Total incl. VAT", po["total"], "currency"), fld("Expected", po["expected_date"], "date"),
                      fld("Issued to supplier", "no")], number=po["number"], status=po["status"],
                     link=f"/procurement/purchase-orders/{po['id']}"),
              table("Order lines", LINE_COLUMNS, po["lines"], totals={"amount": po["net"]}),
              approval_block(approval)]
    summary = (f"{po['number']} for {po['supplier']} was created with a net value of {eur(po['net'])} and is "
               f"awaiting approval by {who_decides(approval)} under the rule \"{approval['policy_rule']}\". It has "
               "not been issued to the supplier.") if approval["status"] == "pending" else result["message"]
    return ToolResult(summary, blocks, status=result["outcome"], approval=approval,
                      records=[{"type": "purchase_order", "id": po["id"], "label": po["number"],
                                "expect": {"status": po["status"], "net": plan["net"],
                                           "supplier_id": plan["supplier_id"]}}],
                      data={"number": po["number"]}, accessed={"purchase_orders": 1, "quotations": 1})


class OrderRef(BaseModel):
    number: str = Field(description="Purchase order number, e.g. PO-2026-0071")


def _preview_issue(ctx: ToolContext, args: OrderRef) -> Preview:
    po = ctx.core.procurement.get_purchase_order(ctx.p, args.number)
    return Preview(title=f"Issue {po['number']}",
                   summary=f"Record {po['number']} ({po['supplier']}, {eur(po['net'])} net) as issued.",
                   fields=[fld("Purchase order", po["number"]), fld("Supplier", po["supplier"]),
                           fld("Net", po["net"], "currency"), fld("Current status", po["status"]),
                           fld("Approval", po["approval"]["status"] if po["approval"] else "none")],
                   args={"number": po["number"]}, warnings=[ISSUE_NOTE])


@tool("procurement.issue_purchase_order", title="Issue a purchase order", args=OrderRef, risk="high",
      permissions=("procurement.manage",),
      description="Records an approved purchase order as issued. EnterpriseOS does not claim a transmission to the "
                  "supplier unless a connector confirmed it.",
      plan=("Find the purchase order.", "Check that its approval request is fully approved.",
            "Show it for confirmation.", "Record the issue.", "Report whether any connector transmitted it."),
      link="/procurement/purchase-orders", preview=_preview_issue,
      examples=("Issue PO-2026-0070 to the supplier", "Release purchase order PO-2026-0069"))
def issue_purchase_order(ctx: ToolContext, args: OrderRef) -> ToolResult:
    result = ctx.core.procurement.issue_purchase_order(ctx.p, args.number)
    po = result["record"]
    blocks = [record(f"Purchase order {po['number']}", "purchase_order", po["id"],
                     [fld("Supplier", po["supplier"]), fld("Net", po["net"], "currency"),
                      fld("Transmitted through a connector", po["transmitted_via"] or "no")],
                     number=po["number"], status=po["status"], link=f"/procurement/purchase-orders/{po['id']}"),
              notice(ISSUE_NOTE, "warning", "Not transmitted")]
    return ToolResult(result["message"], blocks,
                      records=[{"type": "purchase_order", "id": po["id"], "label": po["number"],
                                "expect": {"status": "issued"}}], accessed={"purchase_orders": 1})


# ---------------------------------------------------------------------------------------------- suppliers
class SupplierRef(BaseModel):
    supplier_id: str = Field(description="Supplier id or name")


@tool("procurement.supplier_profile", title="Supplier profile and performance", args=SupplierRef,
      permissions=("procurement.read",), allowed_if=_reads,
      description="A supplier's profile: delivery performance, open orders, spend and (where permitted) open "
                  "invoices.",
      plan=("Find the supplier.", "Compute delivery performance from deliveries.",
            "Read open orders and, if permitted, open invoices."), link="/procurement/suppliers",
      examples=("How is Meridian Logistics performing?", "Tell me about Helvetia Components",
                "Supplier profile for Vertex IT"))
def supplier_profile(ctx: ToolContext, args: SupplierRef) -> ToolResult:
    s = ctx.core.procurement.get_supplier(ctx.p, args.supplier_id)
    perf = s["performance"]
    fields = [fld("Supplies", s["supplies"]), fld("Country", s["country"]),
              fld("Quality rating", s["quality_rating"], "number"), fld("Reliability", s["reliability"], "percent"),
              fld("Payment terms", s["payment_terms"]), fld("Spend, last 12 months", s["spend_12_months"],
                                                            "currency")]
    if s["contract_end_date"]:
        fields.append(fld("Contract ends", s["contract_end_date"], "date"))
    items = [kpi("Deliveries", perf["deliveries"]), kpi("On-time rate", perf["on_time_rate"], "percent"),
             kpi("Overdue now", perf["overdue"], tone="warning" if perf["overdue"] else None),
             kpi("Delivered late", perf["late"]), kpi("Open orders", len(s["open_orders"]))]
    summary = f"{s['name']} ({s['supplies']}): {plural(perf['deliveries'], 'delivery', 'deliveries')} on record"
    if perf["on_time_rate"] is not None:
        summary += f", {perf['on_time_rate']:g}% on time"
    summary += f", {perf['overdue']} overdue now."
    if s["invoices"]:
        items.append(kpi("Unpaid invoices", s["invoices"]["outstanding"], "currency",
                         detail=f"{s['invoices']['overdue_count']} overdue; {s['invoices']['visible']}"))
        summary += (f" Unpaid invoices: {eur(s['invoices']['outstanding'])}, of which "
                    f"{eur(s['invoices']['overdue'])} is overdue.")
    if s["contract_days_left"] is not None:
        summary += f" Its contract ends in {s['contract_days_left']} days."
    blocks = [record(s["name"], "supplier", s["id"], fields, status="preferred" if s["preferred"] else "active",
                     link=f"/procurement/suppliers/{s['id']}", simulated=s["simulated"]), kpis(items),
              table("Recent deliveries", [col("number", "Delivery"), col("description", "Description"),
                                          col("expected_date", "Expected", "date"),
                                          col("actual_date", "Delivered", "date"), col("state", "State", "status"),
                                          col("days_late", "Days late", "days")], s["recent_deliveries"],
                    link=link("/procurement/deliveries", supplier_id=s["id"]))]
    return ToolResult(summary, blocks, accessed={"suppliers": 1, "deliveries": perf["deliveries"]})


@tool("procurement.supplier_performance", title="Supplier performance ranking", args=NoArgs,
      permissions=("procurement.read",), allowed_if=_reads,
      description="Suppliers ranked by on-time delivery rate, from the weakest.",
      plan=("Compute on-time delivery rates from deliveries.", "Rank suppliers from the weakest."),
      link="/procurement/suppliers",
      examples=("Which suppliers are least reliable?", "Rank suppliers by delivery performance",
                "Supplier scorecard"))
def supplier_performance(ctx: ToolContext, args: NoArgs) -> ToolResult:
    data = ctx.core.procurement.supplier_performance(ctx.p)
    rows = [{"supplier": s["name"], "category": s["category"], "quality_rating": s["quality_rating"],
             **s["performance"]} for s in data["items"]]
    blocks = [table("Suppliers by on-time delivery", [col("supplier", "Supplier"), col("category", "Category"),
                                                      col("deliveries", "Deliveries", "number"),
                                                      col("on_time_rate", "On time", "percent"),
                                                      col("late", "Late", "number"),
                                                      col("overdue", "Overdue now", "number"),
                                                      col("avg_days_late", "Avg days late", "number"),
                                                      col("quality_rating", "Quality", "number")], rows,
                    link="/procurement/suppliers")]
    summary = f"{plural(len(rows), 'supplier')} with deliveries on record."
    if rows and rows[0]["on_time_rate"] is not None:
        summary += (f" The weakest is {rows[0]['supplier']} with {rows[0]['on_time_rate']:g}% on time and "
                    f"{rows[0]['overdue']} overdue now.")
    return ToolResult(summary, blocks, accessed={"suppliers": len(rows)})


class ListSuppliers(BaseModel):
    category: str | None = None
    q: str | None = None


@tool("procurement.list_suppliers", title="Supplier directory", args=ListSuppliers,
      permissions=("procurement.read",), allowed_if=_reads, description="The supplier directory.",
      plan=("Read the supplier directory.",), link="/procurement/suppliers",
      examples=("List our suppliers", "Show hardware suppliers", "Which vendors do we use for logistics?"))
def list_suppliers(ctx: ToolContext, args: ListSuppliers) -> ToolResult:
    result = ctx.core.procurement.list_suppliers(ctx.p, category=args.category, q=args.q, page_size=500)
    blocks = [kpis([kpi("Suppliers", result["total"])]),
              table("Suppliers", [col("name", "Supplier"), col("category", "Category"), col("country", "Country"),
                                  col("supplies", "Supplies"), col("quality_rating", "Quality", "number"),
                                  col("reliability", "Reliability", "percent"),
                                  col("payment_terms", "Payment terms")], result["items"],
                    total_rows=result["total"], link=link("/procurement/suppliers", category=args.category))]
    return ToolResult(f"{plural(result['total'], 'supplier')} found.", blocks, data={"count": result["total"]},
                      accessed={"suppliers": result["total"]})


class Deliveries(BaseModel):
    supplier_id: str | None = None


@tool("procurement.overdue_deliveries", title="Overdue deliveries", args=Deliveries,
      permissions=("procurement.read",), allowed_if=_reads,
      description="Deliveries that have missed their expected date and have not arrived.",
      plan=("Read deliveries that are past their expected date and not delivered.", "Group them by supplier."),
      link="/procurement/deliveries", examples=("Which deliveries are overdue?", "Late deliveries from Meridian",
                                                "Show delayed shipments"))
def overdue_deliveries(ctx: ToolContext, args: Deliveries) -> ToolResult:
    result = ctx.core.procurement.list_deliveries(ctx.p, state="overdue", supplier_id=args.supplier_id,
                                                  sort="expected_date", order="asc", page_size=500)
    by_supplier: dict[str, int] = {}
    for row in result["items"]:
        by_supplier[row["supplier"]] = by_supplier.get(row["supplier"], 0) + 1
    worst = max((r["days_late"] for r in result["items"]), default=0)
    blocks = [kpis([kpi("Overdue deliveries", result["total"], tone="warning" if result["total"] else None),
                    kpi("Suppliers affected", len(by_supplier)), kpi("Longest delay", worst, "days")]),
              table("Overdue deliveries", [col("number", "Delivery"), col("supplier", "Supplier"),
                                           col("po_number", "Purchase order"), col("description", "Description"),
                                           col("expected_date", "Expected", "date"),
                                           col("days_late", "Days late", "days"), col("note", "Note")],
                    result["items"], total_rows=result["total"],
                    link=link("/procurement/deliveries", state="overdue", supplier_id=args.supplier_id))]
    summary = f"{plural(result['total'], 'delivery is', 'deliveries are')} overdue"
    if by_supplier:
        summary += ": " + ", ".join(f"{name} {n}" for name, n in sorted(by_supplier.items(), key=lambda x: -x[1]))
        summary += f". The longest delay is {worst} days"
    return ToolResult(summary + ".", blocks, data={"count": result["total"]},
                      accessed={"deliveries": result["total"]})


class SpendArgs(BaseModel):
    period: str | None = Field(None, description="Default this_quarter")


@tool("procurement.spend_analysis", title="Procurement spend", args=SpendArgs, permissions=("procurement.read",),
      allowed_if=_reads,
      description="Committed procurement spend (approved, issued and received purchase orders) by category, "
                  "supplier and month, against the like-for-like previous period.",
      plan=("Sum the net value of approved, issued and received purchase orders.",
            "Compare with the same span of the previous period.", "Break it down by category and supplier."),
      link="/procurement", examples=("How much did procurement spend this quarter?", "Procurement spending by "
                                                                                     "supplier",
                                     "Has procurement expenditure gone up?"))
def spend_analysis(ctx: ToolContext, args: SpendArgs) -> ToolResult:
    data = ctx.core.procurement.spend_analysis(ctx.p, args.period)
    period = data["period"]
    blocks = [kpis([kpi("Spend", data["spend"], "currency"),
                    kpi(f"Previous ({period['previous_label']})", data["previous_spend"], "currency"),
                    kpi("Change", data["change_pct"], "percent"), kpi("Orders", data["orders"])],
                   title=period["label"]),
              chart("Procurement spend by month", "bar", "label",
                    [{"key": "spend", "label": "Spend", "format": "currency"}], data["monthly"]),
              table("By category", [col("category", "Category"), col("orders", "Orders", "number"),
                                    col("spend", "Spend", "currency")], data["by_category"], note=data["note"]),
              table("Top suppliers", [col("supplier", "Supplier"), col("orders", "Orders", "number"),
                                      col("spend", "Spend", "currency")], data["by_supplier"], link="/procurement")]
    summary = f"Procurement spend in {period['label']} is {eur(data['spend'])}"
    if data["change_pct"] is not None:
        direction = "up" if data["change_pct"] >= 0 else "down"
        summary += (f", {direction} {abs(data['change_pct']):g}% on {period['previous_label']} "
                    f"({eur(data['previous_spend'])})")
    if data["by_supplier"]:
        summary += f". The largest supplier is {data['by_supplier'][0]['supplier']}"
    return ToolResult(summary + ".", blocks, data={"spend": data["spend"]},
                      accessed={"purchase_orders": data["orders"]})
