"""French messages and hand-written rules: the cues, checks and parsing work in French too."""
import argparse
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from nsit import cli, hooks, written  # noqa: E402


class FrenchCueTests(unittest.TestCase):
    def test_decisions_are_noticed(self):
        for msg in ["On a décidé avec Paul : le backend sera en NestJS, pas de MongoDB.",
                    "Désormais, on utilise pnpm.",
                    "Ne touche pas au dossier paiement tant que la refonte n'est pas mergée.",
                    "N'utilise jamais npm ici.",
                    "Laisse le module billetterie tranquille pour l'instant.",
                    "Retiens que les prix sont en centimes."]:
            self.assertTrue(hooks._CUE_RE.search(msg), msg)
            self.assertTrue(hooks._STRONG_RE.search(msg), msg)

    def test_task_requests_are_not_strong(self):
        for msg in ["Crée la page d'accueil.", "Le build est toujours cassé, regarde.", "Ajoute un test pour le panier."]:
            self.assertFalse(hooks._STRONG_RE.search(msg), msg)

    def test_broken_again(self):
        for msg in ["Tu as encore utilisé npm !", "Je t'ai déjà dit de ne pas toucher à ce dossier.",
                    "Combien de fois faut-il le répéter ?"]:
            self.assertTrue(hooks._AGAIN_RE.search(msg), msg)
        for msg in ["Ne crée pas encore de code.", "Le backend n'existe pas encore."]:
            self.assertFalse(hooks._AGAIN_RE.search(msg), msg)

    def test_asking_for_the_rules(self):
        for msg in ["Quelles sont les règles du projet ?", "Qu'est-ce qu'on a décidé pour la base ?"]:
            self.assertTrue(hooks._ASK_RULES_RE.search(msg), msg)


class FrenchCheckTests(unittest.TestCase):
    def args(self, **kw):
        base = dict(by=None, everywhere=False)
        base.update(kw)
        return argparse.Namespace(**base)

    def rule(self, text, why="les places doivent être transactionnelles"):
        return {"text": text, "why": why, "source": {"kind": "user", "by": "Awa"}, "paths": [], "when": None}

    def test_person_named_in_french(self):
        for said in ["On a décidé avec Paul : backend en NestJS.", "Paul a décidé qu'on garde PostgreSQL.",
                     "Selon Paul, pas de MongoDB."]:
            notes = cli.source_scope_problems(self.rule("Backend en NestJS"), self.args(), said)
            self.assertTrue(any("Source check" in n and "Paul" in n for n in notes), (said, notes))

    def test_no_person_no_source_note(self):
        notes = cli.source_scope_problems(self.rule("Backend en NestJS"), self.args(),
                                          "On a décidé : le backend sera en NestJS.")
        self.assertFalse(any("Source check" in n for n in notes), notes)

    def test_task_cue_in_french(self):
        notes = cli.source_scope_problems(self.rule("Ajouter un index"), self.args(),
                                          "Quand on ajoute une migration, il faut toujours un index.")
        self.assertTrue(any("Scope check" in n for n in notes), notes)

    def test_french_reasons(self):
        good = ["les tickets doivent être transactionnels, sinon une place peut être vendue deux fois",
                "parce que le dossier est régénéré à chaque build",
                "MongoDB ne garantit pas les transactions multi-documents aussi simplement"]
        for why in good:
            self.assertEqual(cli.reason_problems({"text": "Utiliser PostgreSQL", "why": why}), [], why)
        for why in ["bonne pratique", "par cohérence", "tu as oublié ça deux fois"]:
            self.assertTrue(cli.reason_problems({"text": "Utiliser PostgreSQL", "why": why}), why)

    def test_credentials_in_french(self):
        notes = cli.source_scope_problems(self.rule("Utiliser pnpm ; le mot de passe est dans .env"), self.args(),
                                          "On utilise pnpm.")
        self.assertTrue(any("Text check" in n for n in notes), notes)


class FrenchWrittenRuleTests(unittest.TestCase):
    def watches(self, line):
        return written.watches(None, [("CLAUDE.md:1", line)])

    def test_never_edit_folder(self):
        w = self.watches("- Ne modifiez jamais `src/generated/` : il est régénéré par le build.")
        self.assertEqual([(x["kind"], x["item"], x["strict"]) for x in w], [("path", "src/generated/", True)])
        self.assertEqual(written.reason_of(w[0]["line"]), "il est régénéré par le build")

    def test_use_a_not_b(self):
        self.assertEqual([x["item"] for x in self.watches("- Utilisez `pnpm install`, pas `npm install`.")],
                         ["npm install"])
        self.assertEqual([x["item"] for x in self.watches("- N'utilisez pas `npm install`, mais `pnpm install`.")],
                         ["npm install"])

    def test_descriptions_are_not_rules(self):
        self.assertEqual(self.watches("- Ce fichier n'est pas dans `lib/`."), [])
        self.assertEqual(self.watches("- Le code vit dans `src/app/` et les tests dans `test/`."), [])

    def test_condition_makes_it_a_reminder(self):
        w = self.watches("- Ne lancez pas `npm test` sans base de données.")
        self.assertEqual([(x["item"], x["strict"]) for x in w], [("npm test", False)])


if __name__ == "__main__":
    unittest.main()
