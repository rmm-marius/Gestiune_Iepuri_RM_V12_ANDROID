from sqlalchemy import Column, Integer, String
from backend.database.database import Base

class ReproductionRecord(Base):
    __tablename__ = 'reproduction_records'
    id = Column(Integer, primary_key=True)
    litter_id = Column(String, unique=True, nullable=False)
    male_id = Column(Integer, nullable=False)
    female_id = Column(Integer, nullable=False)
    mating_date = Column(String, nullable=False)
    expected_birth = Column(String, nullable=False)
    birth_date = Column(String)
    weaning_date = Column(String)
    kits_born = Column(Integer, default=0)
    kits_alive = Column(Integer, default=0)
    weaned = Column(Integer, default=0)
    mortality = Column(Integer, default=0)
    transferred_males = Column(Integer, default=0)
    transferred_females = Column(Integer, default=0)
    status = Column(String, nullable=False, default='MONTATA')
    notes = Column(String)
