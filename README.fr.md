# SHADOWSCAN

[English](README.md) | Français

Met de l'ordre dans un dossier encombré : SHADOWSCAN analyse le dossier, repère les doublons et les noms trompeurs, puis propose une destination pour chaque fichier. Vous vérifiez, vous déplacez, et tout rangement s'annule. En français ou en anglais.

Tout se passe sur votre ordinateur. Rien n'est effacé pour de bon, rien n'est écrasé, rien n'est envoyé sur Internet.

![L'accueil : le titre en volume, et une créature qui sort de son ombre](docs/accueil.png)

Chaque fichier est un objet posé au sol, et votre souris tient la lumière. [Voir le film](docs/film.mp4) (28 secondes).

![Le rangement proposé : chaque dossier en rangs, le nom trompeur trahi par son ombre](docs/principal.png)

- La **hauteur** d'un objet suit la taille du fichier, sa silhouette suit son type.
- Ce qui traîne à la racine est en **tas**. Ce qui est dans un dossier est en **rangs**. Quand la proposition arrive, le désordre se range sous vos yeux, mais rien n'a encore bougé sur le disque.
- Une **copie** flotte, sans ombre.
- Un **nom trompeur** a l'air d'un fichier ordinaire. Son ombre dit la vérité.
- L'**onglet** en haut à gauche a des yeux. Il suit la lumière, cherche pendant l'analyse, se méfie d'un nom trompeur et dort quand vous changez de fenêtre.

## Installer et lancer

**Le plus simple, sous Windows :** téléchargez `SHADOWSCAN.exe` depuis la [dernière version](https://github.com/DMK11-JellyFin/SHADOWSCAN/releases/latest) et double-cliquez dessus. Il n'y a rien à installer. Le programme n'est pas signé, SmartScreen peut donc afficher un avertissement : cliquez **Informations complémentaires**, puis **Exécuter quand même**.

**Depuis le code source**, il faut Python 3.10 ou plus récent, sous Windows ou Linux.

**Sous Windows :**

    pip install -r requirements-gui.txt
    python main.py --web

**Sous Ubuntu ou Debian :**

    sudo apt install python3-venv python3-tk alsa-utils libnss3 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 \
        libxcb-shape0 libxkbcommon-x11-0 libxkbfile1
    python3 -m venv .venv
    .venv/bin/pip install -r requirements-gui.txt
    .venv/bin/python main.py --web

**Sous Fedora**, seule la première ligne change :

    sudo dnf install python3-tkinter alsa-lib nss xcb-util-cursor xcb-util-wm xcb-util-keysyms libxkbcommon-x11 libxkbfile

S'il manque encore une bibliothèque, SHADOWSCAN la nomme et donne la commande qui l'installe. Dans les commandes ci-dessous, écrivez `.venv/bin/python` au lieu de `python`.

| Besoin | Commande |
|---|---|
| Ouvrir l'interface | `python main.py --web` |
| Ouvrir et analyser aussitôt | `python main.py --web --scan --folder <dossier>` |
| Sans console (Windows) | `pythonw shadowscan_app.py` |
| Rapports seuls, sans interface | `python main.py --folder <dossier> --output <dossier des rapports>` |
| Ne pas chercher les doublons | ajouter `--no-hash` |
| Choisir la langue de cette ouverture | ajouter `--lang en` ou `--lang fr` |
| Ancienne interface | `python main.py --gui` |

Pour obtenir un logiciel autonome sous Windows, double-cliquez sur `build_exe.bat`. Le résultat est `SHADOWSCAN.exe`, dans le même dossier. Il n'est pas signé : Windows SmartScreen ou un antivirus peut le signaler.

## Où vont les fichiers

Le menu en bas de la fenêtre offre deux façons de ranger :

- **Ranger dans ce dossier** crée des sous-dossiers sur place (Images, Vidéos, Factures…).
- **Ranger dans vos dossiers Windows** (« vos dossiers personnels » sous Linux) envoie les photos dans votre dossier Images, les vidéos dans Vidéos, la musique dans Musique, et les documents, par sujet, dans Documents. La confirmation montre le vrai chemin de chaque dossier et signale ceux que OneDrive envoie en ligne.

Les dossiers qui existent déjà sont réutilisés : si vous avez un dossier « École », les cours y vont.

## Mes dossiers

![La fenêtre Mes dossiers : Licence 2, un dossier par matière, et le nombre de fichiers que chacun recevra](docs/dossiers.png)

**Mes dossiers** crée les dossiers que vous voulez dans Documents, Images, Vidéos ou Musique, sur quatre niveaux au plus : « Licence 2 » avec un dossier par matière, « Sauvegardes », « Voyages »… Écrivez un nom et appuyez sur `Entrée` pour le suivant, ou collez la liste de vos matières, une par ligne. SHADOWSCAN crée les dossiers, puis les propose à chaque analyse.

- Un dossier reconnaît son nom et son abréviation : « Licence 2 » trouve aussi `L2`, « Bases de données » trouve `BDD`.
- Ajoutez les mots que contiennent vraiment vos fichiers : « ospf, vlan » pour Réseaux. La fenêtre montre à mesure combien de fichiers chaque dossier recevra.
- Un sujet comme « cours » amène tout ce qui s'y rapporte (TP, TD, examens). Le dossier le plus précis l'emporte, et un fichier qui parle de deux matières reste dans leur dossier commun.
- Avec l'IA locale, `TP_pointeurs_malloc.pdf` peut trouver « Langage C » alors qu'aucun mot ne correspond.
- Un fichier déjà dans un de ces dossiers y reste, sauf si un dossier plus précis, à l'intérieur, lui convient mieux. Retirer un dossier de la liste ne supprime rien.

## Les copies

Cliquez **Doublons** pour ne voir qu'eux, puis **Mettre à la Corbeille**. Chaque copie est présentée à côté du fichier qui reste, et vous décochez celles que vous voulez garder. Pour une seule copie, sélectionnez-la et appuyez sur `Suppr`. Si SHADOWSCAN a retenu le mauvais original, choisissez-en un autre avec **Garder comme original**.

Juste avant, les deux fichiers sont comparés octet par octet : si l'un a changé depuis l'analyse, la copie reste en place. Une copie se restaure depuis la Corbeille, et la place est libérée quand vous la videz. Là où la Corbeille n'existe pas (clé USB, disque réseau), SHADOWSCAN refuse plutôt que d'effacer.

## Règles ou IA locale

**Règles** est instantané. L'extension décide pour les photos, les vidéos, la musique, les archives et les programmes. Pour un document, un mot sans ambiguïté suffit : « facture », « CV », « TP3 », « ordonnance »…

**IA locale** ajoute un modèle [Ollama](https://ollama.com) pour les documents dont le nom demande réflexion. Il ne peut donc pas mettre une vidéo au mauvais endroit : on ne lui pose pas la question. Il choisit dans une liste de dossiers, d'abord le sujet, puis l'un de [vos dossiers](#mes-dossiers), et chaque nom lui est soumis deux fois, dans un ordre différent. Si les deux réponses diffèrent, SHADOWSCAN garde la règle.

Modèle conseillé : `lfm3:1.7b`, 1,1 Go à télécharger, environ 1,2 Go en mémoire, sans carte graphique.

    ollama pull lfm3:1.7b

SHADOWSCAN prévient si le modèle choisi demande plus de mémoire qu'il n'en reste, et le libère une minute après usage.

Le modèle ne reçoit que des noms de fichiers et de dossiers, jamais leur contenu. Une adresse Ollama qui n'est pas sur votre machine est refusée, tout comme les modèles « cloud », qu'Ollama exécute sur ses propres serveurs.

## Ce qui est garanti

- **Aucun écrasement.** Si un nom est pris, le fichier devient `nom (1).ext`.
- **Rien n'est effacé pour de bon.** Seules les copies identiques peuvent partir, à la Corbeille, et seulement si vous le demandez.
- **Tout s'annule**, même après avoir fermé l'application, depuis **Historique**. Chaque déplacement est noté sur le disque avant d'avoir lieu : une coupure de courant en plein rangement reste annulable.
- **Les noms trompeurs ne sont jamais déplacés d'office.** `facture.pdf.exe`, une extension repoussée par des espaces ou un caractère qui inverse le nom sont signalés.
- **Les projets restent entiers.** Un dossier qui contient `.git`, `package.json`, `.sln`… n'est pas touché.
- **Les dossiers système sont refusés** : Windows, Program Files, AppData, `/usr`, `/etc`, racine d'un disque.
- **Les fichiers OneDrive « en ligne seulement » ne sont pas téléchargés** pour chercher des doublons.

Par défaut, seuls les fichiers placés directement dans le dossier sont rangés. Les sous-dossiers s'activent dans **Réglages**.

## Langue

SHADOWSCAN s'ouvre en français si l'ordinateur est en français, sinon en anglais. Le bouton **EN** ou **FR**, en haut à droite, change de langue sans refaire l'analyse, et le choix est retenu. Pour suivre de nouveau l'ordinateur, passez par **Réglages**.

Les dossiers créés suivent la langue : « Factures » devient « Invoices ». Un dossier déjà créé dans l'autre langue est réutilisé, et les noms de fichiers français restent reconnus en anglais.

## Une scène légère

La scène est dessinée par la carte graphique, sans bibliothèque externe. Mesuré sur un Ryzen 3 7320U avec 27 puis 60 000 fichiers : 60 images par seconde, 2 à 4 % du processeur au repos, environ 500 Mo de mémoire pour toute l'application (800 Mo avec 60 000 fichiers), dont Windows récupère une partie quand il en manque. La scène ralentit quand une autre fenêtre est active et s'arrête après une minute sans mouvement.

Sans carte graphique utilisable, la liste prend la place et tout fonctionne. Si votre système demande moins d'animations, les objets changent de place sans bouger.

![La même vue en thème clair](docs/clair.png)

## Clavier et souris

`/` filtrer, `↑` `↓` parcourir, `Maj` étendre la sélection, `Espace` cocher, `Entrée` changer la destination, `Suppr` mettre une copie à la Corbeille, `Ctrl+A` tout sélectionner, `F5` relancer l'analyse.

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
    src/shelves.py       « Mes dossiers » : quel fichier va dans lequel
    src/trash.py         mise à la Corbeille des copies
    src/reporter.py      rapports CSV et JSON
    src/i18n.py          choix de la langue
    src/lang_en.py       textes, mots et consignes en anglais
    src/system.py        dossiers personnels, thème, mémoire, réglages
    src/webapi.py        pont entre Python et la page
    src/titlebar*.py     barre de titre : Windows, puis Linux (Qt)
    src/blank_window.py  rouvre une fenêtre laissée vide par le pilote graphique (Linux)
    src/webui/           page : HTML, CSS, JavaScript, polices
    src/webui/scene.js   la scène en trois dimensions (WebGL 2)
    src/gui.py           ancienne interface (CustomTkinter)

Le texte français écrit dans le code sert de clé. Pour ajouter une langue, copiez `src/lang_en.py`, traduisez-le et inscrivez-le dans `LANGUAGES` de `src/i18n.py` : les tests signalent chaque texte oublié.

Les polices [Atkinson Hyperlegible Next](src/webui/fonts/OFL.txt) et [Dela Gothic One](src/webui/fonts/OFL-dela-gothic.txt) sont distribuées sous licence SIL OFL 1.1. La première sert aux noms de fichiers parce qu'on n'y confond pas `l`, `I`, `1`, `0` et `O`, ce qui compte quand un nom de fichier cherche à tromper.
