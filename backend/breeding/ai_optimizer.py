
class AIOptimizer:

    def optimize_pairing(self, male, female):

        recommendations = []

        if male.line != female.line:

            recommendations.append(
                "GOOD GENETIC DIVERSITY"
            )

        else:

            recommendations.append(
                "SAME LINE - MONITOR INBREEDING"
            )

        if male.father_id != female.father_id:

            recommendations.append(
                "NO SHARED FATHER"
            )

        if male.mother_id != female.mother_id:

            recommendations.append(
                "NO SHARED MOTHER"
            )

        return recommendations
