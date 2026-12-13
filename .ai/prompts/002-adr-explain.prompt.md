<context>
Dépôt : `repo-kit-marketplace` (public). Lis `AGENTS.md` en entier avant toute modification et respecte ses règles : rien qui nomme un employeur, un client ou un système interne ; skill autonome (fichiers via `${CLAUDE_SKILL_DIR}`) ; la skill ne nomme jamais son propre plugin ; `description` = contrat de déclenchement, sans `<` ni `>` ; bump de version (`plugin.json` + catalogue + `CHANGELOG.md`) dans le même commit ; scripts en stdlib uniquement, sauf `render.py` partagé (via `uv run`).

Besoin de l'utilisateur : il lit mal les ADR en texte brut. Il comprend par le visuel et le pas à pas. Pour une ADR donnée, il veut une page HTML qui lui montre :
- les étapes, dans l'ordre (avant → décision → après) ;
- les enjeux : le problème, les options écartées et pourquoi, les conséquences, les risques ;
- le rôle de chaque élément cité (fichier, outil, script, composant) : ce qu'il fait, qui l'appelle, ce qu'il produit ;
- les tâches de l'ADR (`Tasks`) : lesquelles sont faites, lesquelles restent.

Modèle à suivre : la skill `explain-webpage` du plugin `explain` (`plugins/explain/skills/explain-webpage/`). L'utilisateur s'en sert beaucoup, et ses pages se rapprochent de ce qu'il veut : un seul `index.html` autonome, interactif, thème clair et sombre, lisible sur téléphone, vérifié en headless par `render.py`. Lis son `SKILL.md`, ses `references/` et ses `scripts/` avant de concevoir quoi que ce soit.
</context>

<task>
Deux livrables, dans cet ordre, avec un point d'arrêt entre les deux.

**Étape 1 : l'ADR.**
Écris `docs/adr/0003-<slug>.md` au format exact de `docs/adr/0001-*.md` et `0002-*.md` (en-tête Status/Date/Depends on, Context, Decision, Consequences, checklist `Tasks`). Status : `Proposed`. En anglais, comme les autres ADR. Elle décide :
- une nouvelle skill `explain-adr` dans le plugin `explain`, qui transforme une ADR en page HTML explicative ;
- ce que la page contient : une frise des étapes, un schéma SVG animé du système avant et après la décision, une fiche cliquable par élément cité (rôle, entrées, sorties, liens), un comparatif des options, une carte des enjeux et des risques, l'avancement des `Tasks` ;
- ce qu'elle réutilise de `explain-webpage` : le dossier de sortie `.ai/explain/{topic}/`, `render.py` copié par `tools/sync-shared.py`, la vérification headless ;
- l'entrée : un chemin d'ADR ou un numéro (`0002`), résolu dans `docs/adr/` du dépôt courant ;
- la langue : celle de la demande ; les noms de code restent tels quels ;
- l'ajout de `plugins/explain/skills/explain-adr/` à `MARKETPLACE_LEAK_RECORDS_ALLOWED` dans `marketplace.config.json` : la skill lit les decision records du dépôt, et le leak gate de `tools/validate.py` refuse sinon toute mention de `docs/adr/` ou d'un numéro d'ADR ;
- les options écartées, avec la raison : étendre `explain-webpage` avec un mode ADR ; un diagramme statique seul (`explain-diagram`).
Ajoute la ligne de l'ADR 0003 au tableau « Decided and built » de `AGENTS.md`, avec « No: proposed ».
Corrige aussi dans `AGENTS.md` (section « The repo is public: no leaks ») la phrase qui cite `RECORD_READERS` : ce mécanisme n'existe plus. Remplace-la par : « A skill whose job is to read a repository's own decision records has its folder listed in `MARKETPLACE_LEAK_RECORDS_ALLOWED` of `marketplace.config.json`: it may name the folder and show fictional numbered examples. »

**STOP.** Montre-moi le chemin de l'ADR et un résumé de 5 lignes. Attends mon accord avant l'étape 2.

**Étape 2 : la skill.**
Invoque la skill `skill-creator:skill-creator` et suis son processus pour créer `plugins/explain/skills/explain-adr/` d'après l'ADR 0003 acceptée. Puis :
- ajoute la skill à `README.md` du plugin `explain` et au tableau des plugins de `AGENTS.md` ;
- bump `patch` ou `minor` du plugin `explain` avec `python3 tools/bump.py` ; ajoute la section du `CHANGELOG.md` ;
- génère la page de démonstration sur `docs/adr/0002-marketplace-tools.md` et vérifie-la avec `render.py` (zéro erreur console, chaque contrôle actionné) ;
- coche les `Tasks` réalisées dans l'ADR 0003 et passe la ligne de `AGENTS.md` à « Yes ».
</task>

<constraints>
- Travaille sur une branche : `git switch --no-track -c feat/explain-adr origin/main`. Ne commite rien, ne pousse rien, n'ouvre aucune PR : je relis d'abord.
- Ne modifie aucune copie sous `plugins/*/skills/*/scripts/` ou `references/` qui vient de `shared/` : modifie `shared/`, puis lance `python3 tools/sync-shared.py`.
- Aucune nouvelle dépendance Python. Aucun CDN dans la page : SVG, CSS et JS inline.
- Exemples de la skill : noms neutres et ADR fictives numérotées seulement.
- Ne modifie que les fichiers cités ici. Arrête-toi et demande avant de supprimer un fichier ou de toucher `explain-webpage`, `explain-diagram` ou `explain-text`.
- Si une règle de `AGENTS.md` contredit ce prompt, `AGENTS.md` gagne : signale le conflit.
</constraints>

<done>
Toutes ces commandes passent, et tu me montres leur sortie :
```bash
python3 tools/sync-shared.py --check
python3 tools/validate.py --base-ref origin/main
python3 -I plugins/conventions/skills/marketplace-lint/scripts/check_marketplace.py .
claude plugin validate plugins/explain --strict
claude plugin validate . --strict
python3 -m unittest discover -s plugins/explain/skills/explain-adr/scripts/tests   # si la skill a des scripts
```
Plus : le chemin de la page de démonstration générée pour l'ADR 0002, et la liste des fichiers créés ou modifiés.
</done>
