from sqlalchemy import Column, Integer, String, Float
from backend.database.database import Base

class WeightRecord(Base):
    __tablename__ = 'weight_records'
    id = Column(Integer, primary_key=True)
    rabbit_id = Column(Integer, nullable=False, index=True)
    measured_on = Column(String, nullable=False, index=True)
    weight_kg = Column(Float, nullable=False)
    notes = Column(String)

class FinancialRecord(Base):
    __tablename__ = 'financial_records'
    id = Column(Integer, primary_key=True)
    entry_date = Column(String, nullable=False, index=True)
    category = Column(String, nullable=False)
    direction = Column(String, nullable=False)  # VENIT / CHELTUIALA
    amount = Column(Float, nullable=False)
    rabbit_id = Column(Integer, nullable=True)
    notes = Column(String)

class HerdEvent(Base):
    __tablename__ = 'herd_events'
    id = Column(Integer, primary_key=True)
    rabbit_id = Column(Integer, nullable=False, index=True)
    event_date = Column(String, nullable=False)
    event_type = Column(String, nullable=False)  # MORTALITATE / VANZARE / IESIRE
    reason = Column(String)
    amount = Column(Float)
    notes = Column(String)

class CageMovement(Base):
    __tablename__ = 'cage_movements'
    id = Column(Integer, primary_key=True)
    rabbit_id = Column(Integer, nullable=False, index=True)
    move_date = Column(String, nullable=False)
    from_cage = Column(String)
    to_cage = Column(String, nullable=False)
    notes = Column(String)
