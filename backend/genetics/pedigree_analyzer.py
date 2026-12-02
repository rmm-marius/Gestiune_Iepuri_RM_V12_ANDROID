class PedigreeAnalyzer:
    def __init__(self, session=None, rabbit_model=None):
        self.session=session; self.Rabbit=rabbit_model
        self._by_id={r.id:r for r in session.query(rabbit_model).all()} if session is not None and rabbit_model is not None else {}
        self._memo={}
    def kinship(self, a_id, b_id, memo=None, stack=None):
        if memo is None: memo=self._memo
        if stack is None: stack=set()
        if a_id is None or b_id is None: return 0.0
        key=tuple(sorted((a_id,b_id)))
        if key in memo: return memo[key]
        if key in stack: return 0.0
        a=self._by_id.get(a_id); b=self._by_id.get(b_id)
        if not a or not b: return 0.0
        if a_id==b_id:
            value=(1.0 + self.kinship(a.father_id,a.mother_id,memo,stack))/2.0 if a.father_id and a.mother_id else 0.5
        else:
            stack.add(key)
            if a.father_id or a.mother_id:
                value=(self.kinship(a.father_id,b_id,memo,stack)+self.kinship(a.mother_id,b_id,memo,stack))/2.0
            elif b.father_id or b.mother_id:
                value=(self.kinship(a_id,b.father_id,memo,stack)+self.kinship(a_id,b.mother_id,memo,stack))/2.0
            else:
                value=0.0
            stack.discard(key)
        memo[key]=value
        return value
    def inbreeding(self,rabbit):
        if not rabbit or not rabbit.father_id or not rabbit.mother_id: return 0.0
        return self.kinship(rabbit.father_id,rabbit.mother_id)
    def coefficient_percent(self,rabbit): return round(self.inbreeding(rabbit)*100,2)
    def relationship(self,a,b):
        if not a or not b: return 'UNKNOWN'
        if a.id==b.id: return 'SAME RABBIT'
        if a.father_id and a.father_id==b.father_id and a.mother_id and a.mother_id==b.mother_id: return 'FULL SIBLINGS'
        if a.father_id and a.father_id==b.father_id: return 'HALF SIBLINGS'
        if a.mother_id and a.mother_id==b.mother_id: return 'HALF SIBLINGS'
        if a.father_id==b.id or a.mother_id==b.id or b.father_id==a.id or b.mother_id==a.id: return 'PARENT / CHILD'
        return 'NO DIRECT RELATION FOUND'
    def common_ancestors(self,a,b,generations=8):
        def collect(rid,depth,out,seen):
            if not rid or depth<=0 or rid in seen: return
            seen.add(rid); r=self._by_id.get(rid)
            if not r:return
            for pid in (r.father_id,r.mother_id):
                if pid:
                    p=self._by_id.get(pid)
                    if p: out[p.id]=min(depth,out.get(p.id,depth)); collect(pid,depth-1,out,seen)
        aa={}; bb={}; collect(a.id,generations,aa,set()); collect(b.id,generations,bb,set())
        return [self._by_id[i] for i in aa.keys() & bb.keys() if i in self._by_id]
    def analyze_pair(self,a,b):
        common=self.common_ancestors(a,b); kin=self.kinship(a.id,b.id); rel=self.relationship(a,b)
        return {'relationship':rel,'common':common,'kinship_percent':round(kin*100,2),'risk':'HIGH' if kin>=.125 else 'MEDIUM' if kin>=.0625 else 'LOW'}
