from backend.genetics.pedigree_analyzer import PedigreeAnalyzer

class WrightRebuildEngine:
    """Compatibilitate pentru codul vechi; folosește calculul recursiv unic."""
    def __init__(self,session=None,rabbit_model=None): self.analyzer=PedigreeAnalyzer(session,rabbit_model) if session and rabbit_model else None
    def calculate_simple_wright(self,rabbit):
        if not self.analyzer or not rabbit:return 0.0
        return self.analyzer.coefficient_percent(rabbit)
