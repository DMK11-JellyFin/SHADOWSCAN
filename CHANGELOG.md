# Changelog

## [2.0.2] — 2027-01-02

- Sous Linux, une bande sombre ne borde plus la fenêtre pendant qu'on l'agrandit en thème clair. Le bord prend la couleur
  de la page, et la suit quand on change de thème.

## [2.0.1] — 2026-12-31

- La page suit la fenêtre quand on l'étire par un bord ou un coin. Pendant le geste, la scène est dessinée un peu moins
  finement et rien n'est refait ; elle redevient nette dès qu'on s'arrête. Avant, l'intérieur arrivait en retard.
- Quelque chose se cache sur l'écran d'accueil. À vous de le trouver.

## [2.0.0] — 2026-12-31

### Interface
- Nouvelle interface, ouverte par défaut par `SHADOWSCAN.exe`. Chaque fichier est un objet posé au sol, éclairé par
  trois lampes de couleur que tient la souris. Le désordre se range sous vos yeux, une copie n'a pas d'ombre, un nom
  trompeur est trahi par la sienne. L'ancienne interface reste disponible avec `--gui` et prend le relais si WebView2
  manque.
- La scène se passe de bibliothèque externe, se met en veille quand elle ne sert pas et respecte le réglage « moins
  d'animations ». Sans carte graphique, la liste prend sa place.
- Le détail d'un fichier s'affiche dans l'étiquette en haut à gauche, jamais par-dessus la liste. Pour changer sa
  destination, on clique un dossier au sol ou on écrit son nom.
- La barre de titre est dessinée par l'application, sous Windows comme sous Linux : le nom est l'onglet du dossier, et il
  réagit à ce qui se passe. Déplacement, ancrage et redimensionnement restent ceux du système.
- Le thème sombre éteint la pièce : le sol est presque noir et la souris porte la seule lumière. Chaque couleur y a un
  sens, orange pour ce qui va bouger, turquoise pour les copies, rose pour les pièges.
- Français et anglais : l'application suit la langue de l'ordinateur, et un bouton en change sans refaire l'analyse. Les
  dossiers créés, les règles et les consignes de l'IA suivent. `--lang` pour la ligne de commande. Le README existe dans les deux langues.
- Les copies peuvent être mises à la Corbeille, ensemble ou une par une, après une comparaison octet par octet avec le
  fichier qui reste. Refusé là où Windows effacerait pour de bon.
- La liste n'est plus limitée à 3 000 lignes : essayée avec 60 000 fichiers.
- Historique de tous les rangements, annulables même après avoir fermé l'application.
- L'IA et les déplacements peuvent être arrêtés en cours de route.
- La couleur du système n'est plus reprise par défaut (Réglages).

### Destinations
- « Mes dossiers » : on crée ses propres dossiers et sous-dossiers (« Licence 2 », un dossier par matière, « Sauvegardes »)
  depuis l'application, et chacun reçoit les fichiers qui portent son nom, son abréviation ou les mots qu'on lui ajoute.
- « Ranger dans vos dossiers Windows » : photos dans Images, vidéos dans Vidéos, musique dans Musique, documents par
  sujet dans Documents.
- Les documents sont classés par sujet quand un mot ne laisse aucun doute (« facture », « CV », « TP3 »…).
- Les dossiers déjà présents sont réutilisés, accents et synonymes compris.

### IA locale
- Le modèle n'est plus consulté que pour les documents au nom ambigu. Il choisit dans une liste, et sa réponse n'est
  retenue que s'il la confirme une deuxième fois.
- Avec « Mes dossiers », deux questions courtes plutôt qu'une longue : le sujet, puis lequel de vos dossiers.
- Les modèles « cloud » d'Ollama sont refusés : ils répondent sur `localhost` mais envoient les noms sur Internet.
- Avertissement si le modèle demande plus de mémoire qu'il n'en reste ; mémoire libérée une minute après usage.
- `localhost` ne coûte plus deux secondes d'attente par requête sous Windows.

### Linux
- S'il manque une bibliothèque du système, SHADOWSCAN la nomme et donne la commande qui l'installe, au lieu de s'arrêter
  sur une erreur de Python. Les README donnent l'installation pour Ubuntu, Debian et Fedora.
- Avec certains pilotes graphiques, Qt laisse la fenêtre vide sans rien signaler. SHADOWSCAN s'en aperçoit, se rouvre
  avec un autre réglage et le retient.
- « Afficher dans le dossier » sélectionne le fichier dans Fichiers, Dolphin, Nemo…
- Les rapports vont dans le vrai dossier de documents, même s'il s'appelle « Dokumente » ou « Documentos ».
- Un chemin comme `/home/moi/Images` perdait sa première barre à l'affichage.

### Corrigé
- Une coupure entre un déplacement et l'écriture du journal faisait perdre l'annulation : l'intention est maintenant
  écrite avant l'acte.
- `http://127.exemple.com` et `file://` passaient pour des adresses locales.
- Le rangement des sous-dossiers sortait des fichiers de leurs projets.
- Sous Linux, un fichier apparu entre-temps à la destination pouvait être écrasé.
- Noms trompeurs non détectés : `.lnk`, `.hta`, extension repoussée par des espaces, inversion U+202E.
- Un lien physique comptait comme doublon ; un dossier illisible n'apparaissait dans aucune erreur.
- Les fichiers OneDrive « en ligne seulement » étaient téléchargés pour calculer leur empreinte.
- Un nom de fichier commençant par `=` pouvait être exécuté comme une formule par le tableur qui ouvre le CSV.
- Un rapport exporté après un rangement donnait les anciens chemins.
- Les tests écrivaient dans les vraies préférences de l'utilisateur sous Windows.

### Tests et CI
- La CI GitHub Actions annoncée en 1.1.0 n'existait pas dans le dépôt : elle est ajoutée (Windows et Ubuntu, Python
  3.10 à 3.14, ruff).

## [1.2.0] — 2026-12-23 — « le registre » (à côté)

### Nouvelle interface, en évaluation
- Seconde interface, concept et maquette de Claude (claude.ai) : une feuille de
  registre unique — chaque fichier a sa ligne, son constat (doublon, nom
  trompeur, illisible) et sa destination proposée. Vues « tel qu'il est / après
  rangement / par doublons / par taille », filtre touche `/`, flèches + Espace.
- Fenêtre pywebview (`python main.py --web`), aucun serveur, polices embarquées,
  mode sombre bleu nuit / mode clair papier de registre.
- Même logique testée derrière (scan, plan règles/Ollama, application journalisée,
  annulation, rapports) ; un nom trompeur n'est jamais proposé au déplacement
  d'office. L'interface CustomTkinter reste inchangée (`--gui`) le temps de comparer.
- 7 tests sur le pont Python (33 au total).
- Correctif immédiat : la CSP de la maquette bloquait le pont pywebview
  (`unsafe-eval` manquant) — interface inerte au premier lancement Fedora.
- Revue sur capture appliquée : état « Analyse en cours » (compteur, taille,
  fichier en cours, barre indéterminée, « Arrêter l'analyse »), grand bouton
  « Scanner ce dossier » à vide, choix Règles/IA locale près des vues avec état
  d'Ollama, commandes sans objet désactivées avant résultats, outils du haut
  discrets, vocabulaire « Afficher : actuel / après rangement / doublons /
  taille », contraste des en-têtes renforcé, rendu plafonné à 3 000 lignes.
- Thème automatique (suit l'ordinateur, option clair/sombre forcé, bouton
  d'en-tête cyclique, choix mémorisé) et couleur du système : accent KDE/
  Windows et fond de fenêtre repris pour fondre l'interface dans le décor,
  désactivable dans les Réglages.

## [1.1.4] — 2026-12-23 — « popups dans le thème »

### Interface
- Fini les popups grises de tkinter : confirmations, erreurs, avertissements
  et infos utilisent maintenant des fenêtres dans le thème de l'app (icône
  colorée, boutons d'action explicites : Déplacer, Continuer, Remettre en
  place…), Entrée = valider, Échap = annuler.
- Le sélecteur de dossier (« Parcourir… ») est lui aussi dans le thème :
  chemin éditable, navigation par clic, bouton Accueil, dossiers cachés en
  option. Plus aucun `messagebox` ni `filedialog` dans le code.

## [1.1.3] — 2026-12-23 — « modèles qui réfléchissent »

### Rangement IA
- Les modèles Ollama avec mode réflexion actif par défaut (LFM3…) faisaient
  tomber le classement en timeout : ils réfléchissaient des milliers de
  tokens avant de répondre. SHADOWSCAN demande maintenant les capacités du
  modèle (`/api/show`) et désactive la réflexion (`think: false`) quand elle
  existe. Testé avec LFM3 1.7B : plus de 240 s avant, quelques secondes après.
- Génération plafonnée (`num_predict: 2048`) pour éviter toute réponse
  interminable. Tests dédiés ajoutés (26 au total).

## [1.1.2] — 2026-12-23 — « Fedora »

### Linux
- SHADOWSCAN tourne sous Linux (Fedora…) : interface CustomTkinter, CLI et
  rangement Ollama inchangés. Seule la fabrication du `.exe`
  (`build_exe.bat`) reste propre à Windows.
- Les dossiers système Linux sont désormais refusés comme racine de
  rangement (`/usr`, `/etc`, `/var`, `/home` lui-même…), comme l'étaient
  déjà `Windows` et `Program Files`. Un dossier `dev` dans le home reste
  autorisé. Test dédié ajouté.

## [1.1.1] — 2026-12-12 — « interface vivante »

### Popup et tableau de rangement
- La popup « Changer le dossier » n'est plus la fenêtre blanche de tkinter :
  c'est une vraie fenêtre CustomTkinter dans le thème de l'app (sombre/clair),
  centrée sur la fenêtre, avec le nombre de fichiers sélectionnés, le dossier
  actuel pré-rempli, la validation du nom dans la popup (plus de message
  d'erreur séparé), Entrée pour valider, Échap pour annuler.
- La colonne Source colore la ligne entière : bleu pour l'IA, gris pour les
  règles, vert pour le choix manuel. Le tri du tableau conserve les couleurs.
- Pendant la génération du plan et le déplacement, le statut affiche un
  indicateur animé (⠋⠙⠚…) avec le compteur en direct, au lieu d'un texte fixe.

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
