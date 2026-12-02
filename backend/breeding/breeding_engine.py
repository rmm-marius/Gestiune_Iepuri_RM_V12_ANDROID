from backend.breeding.ai_optimizer import AIOptimizer
from backend.genetics.pedigree_analyzer import PedigreeAnalyzer
from backend.reproduction.reproduction_model import ReproductionRecord
class BreedingEngine:
    def __init__(self,session,rabbit_model):self.session=session;self.Rabbit=rabbit_model;self.genetics=PedigreeAnalyzer(session,rabbit_model);self.ai=AIOptimizer()
    def compatibility(self,male,female):
        if not male or not female or male.sex!='M' or female.sex!='F':
            return {'score':0,'warnings':['SEX INVALID'],'kinship':0,'common':[],'ai_notes':[],'decision':'PERECHE INVALIDĂ','reason':'Selectează un mascul și o femelă.'}
        analysis=self.genetics.analyze_pair(male,female)
        kin=float(analysis['kinship_percent'] or 0)
        relationship=analysis.get('relationship') or 'NO DIRECT RELATION FOUND'
        common=analysis.get('common') or []
        ai_notes=self.ai.optimize_pairing(male,female)
        reasons=[]
        warnings=[]
        if relationship=='PARENT / CHILD': reasons.append('relație directă părinte - descendent')
        elif relationship=='FULL SIBLINGS': reasons.append('frați/surori complete')
        elif relationship!='NO DIRECT RELATION FOUND': warnings.append(relationship)
        if kin>=12.5:
            reasons.append(f'consangvinizare estimată {kin:.2f}% (prag critic ≥ 12.5%)')
            decision='MONTA NU ESTE PERMISĂ'
            score=0
        elif kin>=6.25:
            decision='MONTA NERECOMANDATĂ'
            reasons.append(f'nivel ridicat de consangvinizare: {kin:.2f}%')
            score=40
        elif kin>=3.125:
            decision='ATENȚIE'
            reasons.append(f'nivel moderat de consangvinizare: {kin:.2f}%')
            score=70
        else:
            decision='MONTA RECOMANDATĂ'
            reasons.append('nivel redus de consangvinizare în pedigree-ul disponibil')
            score=100
        if relationship in {'PARENT / CHILD','FULL SIBLINGS'}:
            decision='MONTA NU ESTE PERMISĂ'; score=0
        # AIOptimizer rămâne informativ. Nu poate contrazice verdictul pedigree/Wright.
        return {'score':score,'warnings':warnings,'kinship':kin,'common':common,'ai_notes':ai_notes,'decision':decision,'reason':'; '.join(reasons),'relationship':relationship}
    def recommend_females(self,male):
        if not male or male.sex!='M':
            return []
        females=self.session.query(self.Rabbit).filter(
            self.Rabbit.sex=='F',
            self.Rabbit.status.in_(['ACTIVE','BREEDING'])
        ).all()
        results=[{'female':female, **self.compatibility(male,female)} for female in females]
        rank={'MONTA RECOMANDATĂ':0,'ATENȚIE':1,'MONTA NERECOMANDATĂ':2,'MONTA NU ESTE PERMISĂ':3,'PERECHE INVALIDĂ':4}
        return sorted(results,key=lambda item:(rank.get(item.get('decision'),99),item.get('kinship',999),-item.get('score',0),item['female'].name))

    def top_females(self,male,limit=10):return self.recommend_females(male)[:limit]
