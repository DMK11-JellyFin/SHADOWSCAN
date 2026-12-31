# SHADOWSCAN

Met de l'ordre dans un dossier encombré : SHADOWSCAN analyse le dossier, repère les doublons et les noms trompeurs, puis propose une destination pour chaque fichier. Vous vérifiez, vous déplacez, et tout rangement s'annule.

Tout se passe sur votre ordinateur. Rien n'est supprimé, rien n'est écrasé, rien n'est envoyé sur Internet.

![L'accueil : le titre en volume, et une créature qui sort de son ombre](docs/accueil.png)

Chaque fichier est un objet posé au sol, et votre souris tient la lumière. [Voir le film](docs/film.mp4) (28 secondes).

![Le rangement proposé : chaque dossier en rangs, le nom trompeur trahi par son ombre](docs/principal.png)

- La **hauteur** d'un objet suit la taille du fichier, sa silhouette suit son type.
- Ce qui traîne à la racine est en **tas**. Ce qui est dans un dossier est en **rangs**. Quand la proposition arrive, le désordre se range sous vos yeux, mais rien n'a encore bougé sur le disque.
- Une **copie** flotte, sans ombre.
- Un **nom trompeur** a l'air d'un fichier ordinaire. Son ombre dit la vérité.
- L'**onglet** en haut à gauche a des yeux. Il suit la lumière, cherche pendant l'analyse, se méfie d'un nom trompeur et dort quand vous changez de fenêtre.

## Installer et lancer

Python 3.10 ou plus récent, sous Windows ou Linux.

    pip install -r requirements-gui.txt
    python main.py --web

| Besoin | Commande |
|---|---|
| Ouvrir l'interface | `python main.py --web` |
| Ouvrir et analyser aussitôt | `python main.py --web --scan --folder "%USERPROFILE%\Downloads"` |
| Sans console | `pythonw shadowscan_app.py` |
| Rapports seuls, sans interface | `python main.py --folder <dossier> --output <dossier des rapports>` |
| Ne pas chercher les doublons | ajouter `--no-hash` |
| Ancienne interface | `python main.py --gui` |

Pour obtenir un logiciel autonome, double-cliquez sur `build_exe.bat`. Le résultat est `dist\SHADOWSCAN.exe`. Il n'est pas signé : Windows SmartScreen ou un antivirus peut le signaler.

## Où vont les fichiers

Le menu en bas de la fenêtre offre deux façons de ranger :

- **Ranger dans ce dossier** crée des sous-dossiers sur place (Images, Vidéos, Factures…).
- **Ranger dans vos dossiers Windows** envoie les photos dans votre dossier Images, les vidéos dans Vidéos, la musique dans Musique, et les documents, par sujet, dans Documents. La confirmation montre le vrai chemin de chaque dossier et signale ceux que OneDrive envoie en ligne.

Les dossiers qui existent déjà sont réutilisés : si vous avez un dossier « École », les cours y vont.

## Règles ou IA locale

**Règles** est instantané. L'extension décide pour les photos, les vidéos, la musique, les archives et les programmes. Pour un document, un mot sans ambiguïté suffit : « facture », « CV », « TP3 », « ordonnance »…

**IA locale** ajoute un modèle [Ollama](https://ollama.com) pour les documents dont le nom demande réflexion. Il ne peut donc pas mettre une vidéo au mauvais endroit : on ne lui pose pas la question. Il choisit dans une liste de dossiers, et chaque nom lui est soumis deux fois, dans un ordre différent. Si les deux réponses diffèrent, SHADOWSCAN garde la règle.

Modèle conseillé : `lfm3:1.7b`, 1,1 Go à télécharger, environ 1,2 Go en mémoire, sans carte graphique.

    ollama pull lfm3:1.7b

SHADOWSCAN prévient si le modèle choisi demande plus de mémoire qu'il n'en reste, et le libère une minute après usage.

Le modèle ne reçoit que des noms de fichiers et de dossiers, jamais leur contenu. Une adresse Ollama qui n'est pas sur votre machine est refusée, tout comme les modèles « cloud », qu'Ollama exécute sur ses propres serveurs.

## Ce qui est garanti

- **Aucune suppression, aucun écrasement.** Si un nom est pris, le fichier devient `nom (1).ext`.
- **Tout s'annule**, même après avoir fermé l'application, depuis **Historique**. Chaque déplacement est noté sur le disque avant d'avoir lieu : une coupure de courant en plein rangement reste annulable.
- **Les noms trompeurs ne sont jamais déplacés d'office.** `facture.pdf.exe`, une extension repoussée par des espaces ou un caractère qui inverse le nom sont signalés.
- **Les projets restent entiers.** Un dossier qui contient `.git`, `package.json`, `.sln`… n'est pas touché.
- **Les dossiers système sont refusés** : Windows, Program Files, AppData, racine d'un disque.
- **Les fichiers OneDrive « en ligne seulement » ne sont pas téléchargés** pour chercher des doublons.

Par défaut, seuls les fichiers placés directement dans le dossier sont rangés. Les sous-dossiers s'activent dans **Réglages**.

## Une scène légère

La scène est dessinée par la carte graphique, sans bibliothèque externe. Mesuré sur un Ryzen 3 7320U avec 27 puis 60 000 fichiers : 60 images par seconde, 2 à 4 % du processeur au repos, environ 500 Mo de mémoire pour toute l'application (800 Mo avec 60 000 fichiers), dont Windows récupère une partie quand il en manque. La scène ralentit quand une autre fenêtre est active et s'arrête après une minute sans mouvement.

Sans carte graphique utilisable, la liste prend la place et tout fonctionne. Si votre système demande moins d'animations, les objets changent de place sans bouger.

![La même vue en thème clair](docs/clair.png)

## Clavier et souris

`/` filtrer, `↑` `↓` parcourir, `Maj` étendre la sélection, `Espace` cocher, `Entrée` changer la destination, `Ctrl+A` tout sélectionner, `F5` relancer l'analyse.

À la souris, cliquez la destination d'un fichier dans la liste, puis un dossier au sol. Vous pouvez aussi écrire le nom d'un nouveau dossier.

## Rapports et journaux

**Exporter** écrit `inventory.csv`, `duplicates.csv`, `suspicious_files.csv`, `scan_errors.csv` et `summary.json`. Avec une interface, ils vont dans `Documents\SHADOWSCAN\reports`, et les journaux d'annulation dans le sous-dossier `journals`. Si l'application ne démarre pas, regardez `Documents\SHADOWSCAN\erreur.log`.

## Développer

    python -X utf8 -m unittest discover -s tests
    ruff check .

    main.py              ligne de commande et lancement des interfaces
    shadowscan_app.py    point d'entrée du logiciel (.exe)
    src/scanner.py       inventaire et empreintes SHA-256
    src/analyzer.py      doublons et noms trompeurs
    src/organizer.py     plan, IA locale, déplacements, journaux, annulation
    src/reporter.py      rapports CSV et JSON
    src/system.py        dossiers personnels, thème, mémoire, réglages
    src/webapi.py        pont entre Python et la page
    src/webui/           page : HTML, CSS, JavaScript, polices
    src/webui/scene.js   la scène en trois dimensions (WebGL 2)
    src/gui.py           ancienne interface (CustomTkinter)

Les polices [Atkinson Hyperlegible Next](src/webui/fonts/OFL.txt) et [Dela Gothic One](src/webui/fonts/OFL-dela-gothic.txt) sont distribuées sous licence SIL OFL 1.1. La première sert aux noms de fichiers parce qu'on n'y confond pas `l`, `I`, `1`, `0` et `O`, ce qui compte quand un nom de fichier cherche à tromper.
