# Le firmware CE6000 V2.70, décortiqué

Fichier fourni par Christophe le 14/08/2026 :
`GRAPHTEC-CD/CE6000_FU(v270)/CE6000_V270.x` (4,33 Mo). C'est l'image de
mise à jour, pas un vidage de la machine en marche.

**Le binaire n'est PAS dans ce dépôt** : il appartient à Graphtec. Ce
fichier ne consigne que ce qu'on en a appris. L'image reconstruite et les
extractions restent dans le bac à sable.

## Le format `.x` — enregistrements de 24 octets

> **INCOMPLET, corrigé le 02/12/2026.** Tous les enregistrements ne font
> pas 24 octets, et chacun porte sa VRAIE adresse. La forme générale :
>
>     TT 00 NN  BB BB  HH HH  [NN octets de données]  CK
>
> `NN` = 4, 8, 12 ou 16 octets de données ; `TT` = NN/2 + 3 (donc `0b`
> pour 16, `07` pour 8) ; `BB BB` les 16 bits bas de l'adresse, `HH HH`
> les 16 bits hauts ; `CK` = somme des octets depuis `NN` jusqu'au dernier
> octet de données, modulo 256. Le `0c` pris plus bas pour un « marqueur »
> est l'octet haut de l'adresse : le code est chargé à **0x0C000000**.
>
> Remettre « bout à bout dans l'ordre du fichier » saute les
> enregistrements courts et ignore les adresses : l'image obtenue est
> décalée par endroits (jusqu'à 0x8c0 octets), et un pointeur y tombe au
> milieu d'une fonction. Sans conséquence pour les CHAÎNES, sur lesquelles
> s'appuie la suite de cette note ; rédhibitoire pour désassembler. Il
> faut poser chaque enregistrement à son adresse (image de 0x2c20f0
> octets, trous à FF).

Un en-tête `0b 00`, trois octets d'adresse, un marqueur `0c`, un octet de
drapeau, seize octets de données, une somme de contrôle :

    0b 00 AA AA AA 0c FF  DD DD DD DD DD DD DD DD DD DD DD DD DD DD DD DD  CK

La somme est `CK = somme(octets[2..22]) & 0xff` — **vérifiée sur les
180 607 enregistrements, 100 %**. Les données utiles sont les octets
`[7..23]`.

L'adresse est un mot de 16 bits dans une fenêtre à `0x10xxxx` ; le firmware
est **paginé par banques de 64 Ko**, écrites à la file. Remis bout à bout
dans l'ordre du fichier, on obtient une image linéaire de **2,89 Mo**.

Le script de reconstruction est dans le bac à sable (`fw/`). Il refuse tout
enregistrement dont la somme ne tombe pas juste, et se resynchronise aux
9 sauts de banque.

## Ce que la machine est, au fond

| | |
|---|---|
| processeur | **SH-3** (« Graphtec Simple Debugger for SH-3 Release.1.00.2007 ») |
| système | **ITRON** (`cre_tsk`, `exit_tsk`, `Kernel Trace Monitor`, `ITRON_TraceCount`) |
| repères, en interne | **« Tonbo »** — 蜻蛉, le mot japonais pour un repère de calage |

Décortiquer du code SH-3 sous ITRON sur 2,89 Mo pour trouver POURQUOI le
scan lancé du PC échoue là où celui du panneau réussit serait un chantier
de plusieurs semaines, à l'issue incertaine. **Ce n'est pas fait, et je ne
promets pas de le faire.** Ce qui suit vient des chaînes de caractères, pas
du désassemblage — et ça suffit à faire avancer le vrai problème.

## Le message que Christophe a vu, enfin nommé

Le firmware porte DEUX messages d'erreur de scan distincts, de deux chemins
de code différents :

| affiché | anglais d'origine | sens réel (par le portugais, sans ambiguïté) |
|---|---|---|
| `ERREUR SCAN REPER!` | `MARK SCAN ERROR!` | `ERRO MED. MARCAS` — erreur de **mesure** |
| `MARQUE SCAN ERREUR` | (2ᵉ variante) | `ERRO LEITURA DAS MARCAS` — erreur de **LECTURE** |

Christophe a eu la seconde, sur la feuille aux repères rallongés : **« la
tête a trouvé où lire et n'a pas réussi à LIRE »**. Ce n'est ni une affaire
de position ni de géométrie — c'est le signal du capteur qui n'a pas suffi.
Elle est d'ailleurs suivie de `RETRY` (« 1 RECOMMENCEZ »).

Cela **confirme** la piste de `SENSING SPEED` : le manuel dit qu'une
détection qui rate à la lecture s'améliore en LENTE, et c'est exactement le
défaut nommé ici. Voir [protocole_arms.md].

## Comment la machine décide qu'un repère est là

Le débogueur intègre tout un jeu de commandes « Tonbo » qui met la logique
à nu :

    cmd adc     Tonbo AD get         — lit la valeur brute du capteur
    cmd trate   Set threshold rate   — le SEUIL est un POURCENTAGE d'un pic
    cmd tbave   move average number  — le signal est moyenné sur N mesures
    cmd tsttb   PEAK_GET / AVE_PEAK_GET
    cmd tg      gain auto set         — depuis « Manufactur » ou « User »
    cmd sct     Tonbo search test

Le seuil de détection n'est donc pas un niveau absolu : c'est un
**pourcentage d'un pic mesuré**, calculé « Search & calculation Threshold »
soit depuis les données d'usine, soit depuis les données utilisateur. Le
vidage de la machine dit `RM SENSOR LEVEL ADJ SELECT=USER`.

> **Non retrouvé dans le code (02/12/2026)** : le panneau et le PC appellent
> le même moteur de balayage, après le même préambule. Voir la dernière
> section.

**Hypothèse, à marquer comme telle :** la détection MANUELLE au panneau
recalcule ce seuil sur la matière présente (c'est ce que fait « recalibrer
le capteur »), tandis que le chemin déclenché du PC réutilise le seuil
stocké. Cela collerait avec le seul fait solide qu'on tient depuis le
début — le scan manuel réussit, le scan PC échoue, sur la même feuille et
la même calibration. Non prouvé : il faudrait le voir dans le code, ou le
mesurer via `cmd adc`.

## Un mode service existe — hors de portée par l'USB d'impression

Le firmware contient un menu de maintenance complet : `MAINTENANCE MODE`,
`SELF TEST`, un `ARMS menu` avec `TEST ARMS SENSOR`, `Monitor XY`,
**`Output last scan`** (qui donnerait ce que le capteur a vu au dernier
essai), et un débogueur série `gsd>` avec lecture/écriture mémoire.

**On n'a PAS la combinaison de touches qui y entre**, et le `gsd>` répond
sur une liaison série/réseau, pas sur `/dev/usb/lp0`. Surtout : y écrire en
mémoire sur la vraie machine, à l'aveugle, est exactement le genre de sonde
risquée que la prudence d'atelier interdit. **Ne pas tenter d'entrer dans
ce mode sans la procédure officielle.** C'est noté comme une piste, pas
comme une manœuvre.

Ce que ça vaut quand même : si un jour on trouve l'entrée documentée,
`Output last scan` et `cmd adc` diraient d'un coup si le capteur voit le
repère — la question qu'on se pose depuis le début.

## Désassemblé le 02/12/2026

Le chantier annoncé plus haut comme incertain a été entamé ce jour-là, à
la demande de Christophe, sur l'image refaite aux bonnes adresses, avec
`cstool sh3be` (capstone). Ce qui suit est LU dans le code ; ce qui a été
essayé ensuite sur la machine est dans [protocole_arms.md], section
« Relu sur le firmware ».

Les adresses sont celles du code chargé, moins 0x0C000000.

| quoi | où |
|---|---|
| octet rendu par `ESC.C11:` | RAM 0xc491c94 |
| drapeau posé par `ESC.C12:` | RAM 0xc498d27 |
| tableau rendu par `OZ` (4 couples) | RAM 0xc498aa8 |
| code de fin du moteur de balayage (0 trouvé ; 1, 2, 6 échecs ; 4 mode invalide) | RAM 0xc498d26 |
| répartiteur des commandes à deux lettres | chaîne de comparaisons 0x24bc4–0x24d06 |
| répartiteurs `TB` (deux, presque jumeaux) | 0x670fe et 0x66ac4 (tables 0xf9f40–0xfa4e0) |
| `OZ` | 0x66858 |
| `TC` | 0x4034c ; au-delà de 1000 : 0xb55ec |
| entrée d'une recherche côté `TB` | 0x67968, puis 0x67bc0, puis 0x67f20 |
| **moteur de balayage du capteur** | **0x45c14**, sous-routines 0x44154–0x48760 |
| appels du moteur depuis le panneau | 0xb4436, 0xb538c, 0xb5424 |

Les commandes à deux lettres reconnues : `DP EP LP MP MA OP RP RC SP SA
^P ZP FD FR FS FC NP SO OZ TB TC TT FG ZF`.

`TC<n>` avec n < 61 : 42 routines réelles (1–5, 7–18, 20–38, 51–55, 60).
`TC` à quatre chiffres : le millier dit écrire (1), lire (2) ou un autre
mode (4), le reste est un groupe de 0 à 11, plus un groupe 50 ; les
routines de chaque groupe sont dans des tables remplies au démarrage, non
lues.

Trois cas où une recherche demandée par `TB` finit sans que la tête
bouge : un bit à zéro (bit 3 de 0xc402af2) fait ignorer la commande sans
toucher à l'état ; un octet non nul du bloc de réglages courant donne 10
d'emblée ; une distance annoncée inférieure à une fois et demie un autre
argument aussi. Les deux premiers ne sont pas rattachés à un réglage du
panneau.

**Non lu** : l'intérieur du moteur de balayage (seuils, largeur de trait
attendue), lequel des deux répartiteurs `TB` sert derrière `ESC.v:`, ce
qui fixe le mode de recherche côté PC.

Le menu de service du capteur existe bien dans les chaînes (« Tonbo Data
Settings » : gain et seuil d'usine ou d'utilisateur, « A/D read current
position », « Tonbo test », « Output last scan »). La mise en garde de la
section précédente tient toujours : on n'y entre pas sans la procédure
officielle.
