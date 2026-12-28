"""GET /reports/sales for staff. (Milestone 7)"""

from collections import Counter

from fastapi import APIRouter
from sqlmodel import select

from app.database import SessionDep
from app.models import Order
from app.schemas import SalesReport
from app.security import StaffUser

router = APIRouter(prefix="/reports", tags=["reports"])


@router.get("/sales")
def sales_report(staff: StaffUser, session: SessionDep) -> SalesReport:
    orders = session.exec(select(Order)).all()
    
    by_status = Counter(o.status for o in orders)
    
    revenue = sum(o.total for o in orders if o.status == "delivered")
    
    delivered_orders = [o for o in orders if o.status == "delivered"]
    item_counts = Counter()
    for o in delivered_orders:
        for item in o.items:
            item_counts[item.dish_name] += item.quantity
            
    best_seller = item_counts.most_common(1)[0][0] if item_counts else None
    
    return SalesReport(
        orders=len(orders),
        by_status=dict(sorted(by_status.items())),
        revenue=revenue,
        best_seller=best_seller
    )
