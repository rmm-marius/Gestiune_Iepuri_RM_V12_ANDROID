
class GeneticGraphEngine:

    def __init__(self, session, rabbit_model):

        self.session = session
        self.Rabbit = rabbit_model

    def normalize_name(self, name):

        if not name:
            return ""

        return str(name).strip().upper()

    def infer_sex(self, name):

        name = self.normalize_name(name)

        if name.startswith("M"):
            return "M"

        if name.startswith("F"):
            return "F"

        return "UNKNOWN"

    def rebuild_relationships(self):

        rabbits = self.session.query(
            self.Rabbit
        ).all()

        name_map = {}

        for rabbit in rabbits:

            rabbit.name = self.normalize_name(
                rabbit.name
            )


            name_map[rabbit.name] = rabbit

        self.session.commit()

        repaired = 0

        for rabbit in rabbits:

            if rabbit.father_id:

                father = self.session.query(
                    self.Rabbit
                ).filter_by(
                    id=rabbit.father_id
                ).first()

                if father:
                    father.sex = "M"

            if rabbit.mother_id:

                mother = self.session.query(
                    self.Rabbit
                ).filter_by(
                    id=rabbit.mother_id
                ).first()

                if mother:
                    mother.sex = "F"

            repaired += 1

        self.session.commit()

        return repaired

    def pedigree_tree(self, rabbit, depth=4, visited=None):
        visited = set() if visited is None else set(visited)
        if not rabbit or depth <= 0 or rabbit.id in visited:
            return {}
        visited.add(rabbit.id)
        tree = {"id": rabbit.id, "name": rabbit.name, "father": None, "mother": None}
        if rabbit.father_id:
            father = self.session.query(self.Rabbit).filter_by(id=rabbit.father_id).first()
            tree["father"] = self.pedigree_tree(father, depth - 1, visited)
        if rabbit.mother_id:
            mother = self.session.query(self.Rabbit).filter_by(id=rabbit.mother_id).first()
            tree["mother"] = self.pedigree_tree(mother, depth - 1, visited)
        return tree
