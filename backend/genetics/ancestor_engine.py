class AncestorEngine:

    def __init__(self, session, rabbit_model):

        self.session = session
        self.Rabbit = rabbit_model

    def get_rabbit(self, rabbit_id):

        return self.session.query(
            self.Rabbit
        ).filter_by(
            id=rabbit_id
        ).first()

    def get_ancestors(
        self,
        rabbit_id,
        generations=4,
        ancestors=None
    ):

        if ancestors is None:
            ancestors = set()

        if rabbit_id in ancestors:
            return ancestors
        ancestors.add(rabbit_id)
        rabbit = self.get_rabbit(
            rabbit_id
        )

        if not rabbit:
            return ancestors

        if generations <= 0:
            return ancestors

        for parent_id in [
            rabbit.father_id,
            rabbit.mother_id
        ]:

            if parent_id:

                parent = self.get_rabbit(
                    parent_id
                )

                if parent:


                    self.get_ancestors(
                        parent.id,
                        generations - 1,
                        ancestors
                    )

        return ancestors

    def common_ancestors(
        self,
        rabbit1,
        rabbit2
    ):

        a1 = self.get_ancestors(
            rabbit1.id
        )

        a2 = self.get_ancestors(
            rabbit2.id
        )

        return list(
            a1.intersection(a2)
        )