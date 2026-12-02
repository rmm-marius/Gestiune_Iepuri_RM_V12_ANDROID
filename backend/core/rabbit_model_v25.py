from sqlalchemy import Column, Integer, String, ForeignKey, Float
from backend.database.database import Base

class Rabbit(Base):
    __tablename__ = 'rabbits'
    id = Column(Integer, primary_key=True)
    name = Column(String, unique=True, nullable=False)
    tattoo = Column(String, unique=True, nullable=True)
    cage_code = Column(String, nullable=True)
    breed = Column(String, nullable=True)
    color = Column(String, nullable=True)
    line = Column(String, nullable=True)
    sex = Column(String, nullable=False)
    status = Column(String, nullable=False, default='ACTIVE')
    birth_date = Column(String, nullable=True)
    acquired_date = Column(String, nullable=True)
    retired_date = Column(String, nullable=True)
    death_date = Column(String, nullable=True)
    weight_kg = Column(Float, nullable=True)
    father_id = Column(Integer, ForeignKey('rabbits.id'), nullable=True, index=True)
    mother_id = Column(Integer, ForeignKey('rabbits.id'), nullable=True, index=True)
    father_name_external = Column(String, nullable=True)
    mother_name_external = Column(String, nullable=True)
    notes = Column(String, nullable=True)
    origin_litter_id = Column(String, nullable=True, index=True)
