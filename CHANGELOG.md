# Changelog

## [1.1.0] — 2026-12-11 — « confiance »

### Sécurité du rangement
- Le journal d'annulation est écrit sur le disque **avant le premier déplacement**,
  puis **après chaque déplacement** (avant : tous les 25 déplacements et à la fin
  seulement — un plantage avant 25 fichiers ne laissait aucun journal).
- Chaque journal a un nom unique (microsecondes + compteur) : deux rangements
  dans la même seconde ne s'écrasent plus.
- `apply_moves` refuse désormais une **source hors du dossier choisi**, comme
  il refusait déjà une destination hors dossier.
- Le rangement récursif ne descend plus dans `AppData` (ni `Application Data`,
  `Local Settings`) : un rangement depuis le dossier utilisateur ne touche plus
  aux données d'applications.
- L'application du plan est **annulable** en cours de route (le bouton
  « Générer le plan » devient « Annuler ») : avant, l'annulation était ignorée
  pendant les déplacements.

### Ollama reste local
- `list_models` et `ai_assign` refusent toute URL qui n'est pas locale
  (`localhost`, `127.x`, `::1`) : les noms de fichiers ne quittent pas la
  machine. L'interface affiche l'erreur au lieu de contacter le serveur.

### Scan plus rapide
- Le hachage SHA-256 ne lit plus que les fichiers dont la **taille apparaît au
  moins deux fois** : une taille unique ne peut pas être un doublon.
  Sur un dossier de 1 000 fichiers tous de tailles différentes, le scan ne lit
  plus aucun contenu pour le hachage.
- L'annulation est testée **pendant** le hachage d'un gros fichier, pas
  seulement entre les fichiers.
- Les fichiers vides ne forment plus un groupe de doublons.

### Tests et CI
- Nouveaux tests `tests/test_organizer.py` (journal, annulation, garde
  localhost, dossiers protégés, chemins) et compléments dans
  `tests/test_scanner.py` (hachage ciblé, fichiers vides, annulation).
- CI GitHub Actions : tests sur Windows et Ubuntu, Python 3.11 à 3.13.
