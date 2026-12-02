from sqlalchemy import Column,Integer,String
from backend.database.database import Base
class HealthRecord(Base):
    __tablename__='health_records'
    id=Column(Integer,primary_key=True)
    rabbit_id=Column(Integer,nullable=False,index=True)
    event_type=Column(String,nullable=False)
    event_date=Column(String,nullable=False)
    product=Column(String)
    dose=Column(String)
    next_due=Column(String)
    notes=Column(String)
    event_status=Column(String,nullable=False,default="EFECTUAT")
