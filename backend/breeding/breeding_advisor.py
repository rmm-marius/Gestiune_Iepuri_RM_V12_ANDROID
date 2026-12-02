from backend.breeding.breeding_engine import BreedingEngine
class BreedingAdvisor:
    def __init__(self,session,rabbit_model): self.engine=BreedingEngine(session,rabbit_model)
    def recommend_females(self,male,limit=10): return self.engine.top_females(male,limit)
