from collections import defaultdict

class PedigreeEngine:
    def __init__(self, session, rabbit_model):
        self.session = session
        self.Rabbit = rabbit_model

    def get_rabbit(self, rabbit_id):
        return self.session.query(self.Rabbit).filter_by(id=rabbit_id).first()

    def build_tree(self, rabbit_id, generations=3, visited=None):
        visited = set() if visited is None else set(visited)
        if rabbit_id in visited:
            return {}
        rabbit = self.get_rabbit(rabbit_id)
        if not rabbit:
            return {}
        visited.add(rabbit_id)
        tree = {"id": rabbit.id, "name": rabbit.name, "father": None, "mother": None}
        if generations > 0:
            if rabbit.father_id:
                tree["father"] = self.build_tree(rabbit.father_id, generations - 1, visited)
            if rabbit.mother_id:
                tree["mother"] = self.build_tree(rabbit.mother_id, generations - 1, visited)
        return tree

    def relationship_check(self, rabbit1, rabbit2):
        if rabbit1.id == rabbit2.id: return "SAME RABBIT"
        if rabbit1.father_id==rabbit2.id or rabbit1.mother_id==rabbit2.id or rabbit2.father_id==rabbit1.id or rabbit2.mother_id==rabbit1.id: return "PARENT / CHILD"
        if rabbit1.father_id and rabbit1.father_id==rabbit2.father_id and rabbit1.mother_id and rabbit1.mother_id==rabbit2.mother_id: return "FULL SIBLINGS"
        if rabbit1.father_id and rabbit1.father_id==rabbit2.father_id: return "HALF SIBLINGS"
        if rabbit1.mother_id and rabbit1.mother_id==rabbit2.mother_id: return "HALF SIBLINGS"
        return "SAFE"

    def calculate_wright(self, rabbit):
        from backend.genetics.pedigree_analyzer import PedigreeAnalyzer
        return PedigreeAnalyzer(self.session, self.Rabbit).coefficient_percent(rabbit)
