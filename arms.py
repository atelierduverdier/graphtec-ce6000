#!/usr/bin/env python3
"""Le print & cut : ce que la machine attend d'une feuille imprimée.

ARMS lit des repères imprimés pour retrouver où le dessin s'est réellement
posé, puis découpe dessus. Ce module ne pilote rien — il **lit** les
réglages de la machine et signale ce qui contredit la feuille qu'on
s'apprête à employer.

Il existe parce que le 13/08/2026, `MARK TYPE=2` est resté invisible des
heures dans un vidage de configuration pendant qu'on cherchait ailleurs.
Un réglage qui décide de tout et que personne ne regarde vaut une panne.

CE QUI EST MESURÉ, ET CE QUI NE L'EST PAS. Le point de chute du type 2 a
été relevé sur le papier, en trois croix comparées à celle du gabarit. Le
type 1 ne l'a pas été. Les deux sont ici, mais pas au même titre.
"""

import os
import select
import time

import conditions
import etat_machine

# Le CD livré avec la machine porte les gabarits de Graphtec, datés de 2008 :
# `GRAPHTEC-CD/ARMS Test Files/ARMStest_type{1,2}.pdf`. Ils valent mieux que
# tout ce qu'on redessine, et leurs cotes sont relevées sur le fichier même,
# pas recopiées d'une documentation.
CHEMIN_CD = "~/Projets/logiciels/GRAPHTEC-CD/ARMS Test Files"

# Mesuré, pas supposé : réponse de `OF;`. Recopié ici parce qu'importer
# svg2hpgl entraînerait svg_import, donc LaserAtelier, pour un seul entier.
# Un test le compare à sa source — voir test_unites_accordees.
UNITES_PAR_MM = 40

PAGE = (208.8, 296.3)     # mm — ce n'est PAS de l'A4, d'où le piège ci-dessous
BRANCHE = 20.0            # longueur d'une branche de L

# Le maximum que la machine sache DÉCLARER. Le manuel (f90bbf.pdf,
# « Dimension des Repères », p. 5-12) donne 4 à 20 mm.
#
# Le papier, lui, peut porter plus long : c'est l'essai ouvert le
# 14/08/2026. Mais `TB51` doit rester dans la plage, sinon on annonce à la
# machine une taille qu'elle ne sait pas représenter — et une commande
# hors bornes ne se signale pas forcément par un refus propre.
BRANCHE_MAX_DECLAREE = 20.0
CROIX = 40.0              # la croix témoin au centre des quatre repères

# Boîte englobante des quatre repères, identique pour les deux types.
BOITE = (150.0, 160.0)

GABARITS = {
    1: dict(fichier="ARMStest_type1.pdf",
            angles="branches vers le BORD — repères hors de la zone de découpe",
            # L'angle du L est au coin INTÉRIEUR de la boîte : la distance
            # d'angle à angle vaut donc 110 x 120, pas 150 x 160. NON VÉRIFIÉ
            # sur la machine — ne pas s'en servir comme d'un fait.
            ecarts=None,
            chute=None),
    2: dict(fichier="ARMStest_type2.pdf",
            angles="branches vers le DESSIN — repères dans la zone de découpe",
            ecarts=(150.0, 160.0),
            # MESURÉ le 13/08/2026 en trois croix : le centre des quatre
            # repères tombe à 75 ; 75 mm de l'origine posée par la détection.
            # La géométrie en prédisait 75 ; 80 — les 5 mm de l'axe d'avance
            # restent INEXPLIQUÉS. Voir notes/protocole_arms.md.
            chute=(75.0, 75.0)),
}

# Les clés du vidage `TC2009,5` qui décident d'une détection, et leur nom
# en clair. L'ordre est celui dans lequel on veut les lire, pas celui de
# la machine.
UTILES = [
    ("MARK TYPE", "type de repère"),
    ("NUMBER OF POINTS", "nombre de points"),
    ("MARK SIZE", "taille des repères (mm)"),
    ("MARK AUTO SCAN", "recherche automatique"),
    ("SENSING LEVEL(X,Y)", "niveau de détection"),
    ("MARK DISTANCE x,y", "distance entre repères"),
    ("MARK OFFSET x,y", "offset origine / repère"),
    ("MARK SCAN MODE", "mode de balayage"),
    ("SENSING SPEED", "vitesse de détection"),
    ("RM SENSOR LEVEL ADJ SELECT", "calibration employée"),
]


def reglages(sections):
    """Section `[ARMS]` d'un vidage -> [(libellé, clé, valeur)].

    `sections` vient de `etat_machine.analyser()`. Rend une liste plutôt
    qu'un dictionnaire : l'ordre de lecture porte du sens, le type de
    repère d'abord parce que c'est lui qui fait rater une détection sans
    qu'on comprenne pourquoi.
    """
    arms = sections.get("ARMS", {})
    return [(libelle, cle, arms.get(cle, "?")) for cle, libelle in UTILES]


def lire(periph=None, fd=None):
    """Interroge la machine et rend ses réglages ARMS.

    Passe par `TC2009,5`, qui rend la configuration entière en clair. Ne
    PAS appeler juste avant un envoi : une grosse lecture laisse la
    machine muette si l'on referme le périphérique derrière.
    """
    texte = (etat_machine.lire(periph, fd) if periph
             else etat_machine.lire(fd=fd))
    return reglages(etat_machine.analyser(texte))


def _nombre(texte):
    """Premier nombre d'une valeur du vidage, ou None. `20.0` -> 20.0."""
    chiffres = ""
    for c in str(texte):
        if c.isdigit() or (c == "." and "." not in chiffres):
            chiffres += c
        elif chiffres:
            break
    try:
        return float(chiffres)
    except ValueError:
        return None


def desaccords(reglages_lus, type_gabarit=2, branche=BRANCHE):
    """Ce qui, dans la machine, contredit le gabarit qu'on va employer.

    Rend une liste de phrases. Vide = rien à signaler, ce qui ne veut pas
    dire que la détection réussira : ce module ne voit que les réglages,
    pas la feuille.
    """
    lu = {cle: valeur for _, cle, valeur in reglages_lus}
    ennuis = []

    type_machine = _nombre(lu.get("MARK TYPE"))
    if type_machine is not None and int(type_machine) != int(type_gabarit):
        ennuis.append(
            f"la machine cherche des repères de TYPE {int(type_machine)}, "
            f"le gabarit porte du TYPE {int(type_gabarit)} — elle balaiera "
            f"en cherchant une forme absente du papier, et s'arrêtera sur "
            f"le bord de la feuille, qui offre le même contraste.")

    # La vitesse de balayage. Elle figure dans le vidage depuis le
    # 11/08/2026 et n'avait jamais été lue — comme `MARK TYPE=2`, qui est
    # resté invisible des heures pendant qu'on cherchait ailleurs. Le
    # manuel est explicite (f90bbf.pdf, « Régler la vitesse de
    # détection », p. 5-26) :
    #
    #     La détection peut échouer si la vitesse de détection est trop
    #     grande […] Le paramètre par défaut est réglé sur « NORMAL »,
    #     mais la détection peut être améliorée si la vitesse de détection
    #     est sur « LENTE ».
    #
    # Ce n'est pas une contradiction avec le gabarit, donc pas une faute
    # au sens des autres lignes — mais c'est le remède que la notice donne
    # elle-même pour une détection qui rate, et le taire reviendrait à le
    # laisser invisible une fois de plus.
    #
    # « ? » est ce que `reglages` met pour une clé ABSENTE du vidage.
    # Réclamer LENTE dans ce cas reviendrait à signaler un réglage qu'on
    # n'a pas lu — inventer un ennui vaut moins que se taire.
    vitesse = (lu.get("SENSING SPEED") or "").strip().upper()
    if vitesse not in ("", "?", "SLOW"):
        ennuis.append(
            f"vitesse de détection sur {vitesse}. Le manuel (p. 5-26) dit "
            f"qu'une détection qui échoue s'améliore en LENTE : "
            f"PAUSE/MENU > 2 (ARMS) > POSITION jusqu'à PARAM ARMS (4/4) > "
            f"1 (VITESSE DETECTION) > 1 (LENTE). Jamais essayé.")

    taille = _nombre(lu.get("MARK SIZE"))
    if taille is not None and abs(taille - branche) > 0.05:
        # Les deux sens ne sont PAS symétriques, et les confondre faisait
        # crier une alerte sur un essai délibéré.
        #
        # Branches plus COURTES que MARK SIZE : la machine cherche plus de
        # matière qu'il n'y en a, et s'arrête sur le premier contraste
        # venu — le bord de la feuille. C'est une faute.
        #
        # Branches plus LONGUES : elle en trouve plus que prévu là où elle
        # regarde. Le manuel dit que de grands repères se détectent mieux
        # sur une impression de travers, et 20 mm est le maximum qu'elle
        # sache DÉCLARER — pas forcément ce qu'elle sait lire. C'est un
        # essai, pas un désaccord.
        if branche < taille:
            ennuis.append(
                f"MARK SIZE vaut {taille:g} mm et les branches du gabarit "
                f"font {branche:g} mm : la machine cherchera plus de "
                f"matière qu'il n'y en a, et s'arrêtera sur le premier "
                f"contraste venu — le bord de la feuille.")
        else:
            ennuis.append(
                f"branches de {branche:g} mm pour un MARK SIZE de "
                f"{taille:g} mm — voulu, si c'est l'essai des repères "
                f"rallongés. Le papier en offre plus que la machine n'en "
                f"cherche, ce qui ne peut pas la gêner ; mais ce n'est pas "
                f"écrit dans la notice, et seule la feuille le dira.")

    if lu.get("MARK AUTO SCAN") == "OFF":
        ennuis.append(
            "MARK AUTO SCAN est sur OFF : il faudra amener la pointe de "
            "l'outil dans l'angle du premier repère avant de lancer la "
            "détection (menu ARMS, LECTURE MANUELLE REPERES).")

    return ennuis


# ======================================================================
# LA FEUILLE À IMPRIMER : le dessin ENTOURÉ de ses repères
# ======================================================================


def _coin(x, y, sx, sy, branche, epaisseur):
    """Un L plein dont l'angle est en (x, y) et dont les branches vont
    vers (sx, sy)."""
    e, b = epaisseur, branche
    return [(x, y), (x + sx*b, y), (x + sx*b, y + sy*e), (x + sx*e, y + sy*e),
            (x + sx*e, y + sy*b), (x, y + sy*b)]


# A4 dans les AXES DE LA MACHINE : avance d'abord, chariot ensuite. La
# feuille entre par le petit côté, donc l'avance court sur les 297 mm et
# le chariot sur les 210. L'écrire (210, 297) — l'ordre d'un format de
# papier — plaçait l'écart d'avance dans la largeur : pour un dessin de
# 175,9 mm et 25 mm de marge, le premier repère tombait à MOINS 8 mm du
# bord, c'est-à-dire hors de la feuille. Trouvé le 14/08/2026 parce que
# Christophe s'est demandé s'il ne fallait pas plus de marge en bas.
A4 = (297.0, 210.0)


def _poser_visuel(visuel, place, dx, dy, page_h):
    """Le dessin d'origine, mis à l'échelle et posé sur la feuille.

    Un `<svg>` imbriqué : son `viewBox` cadre l'emprise du dessin DANS SON
    FICHIER, et ses `x`/`y`/`width`/`height` disent où la poser sur la
    page. Le contenu garde donc ses aplats et ses couleurs, sans qu'on ait
    à les comprendre — on ne les recopie pas, on les transporte.

    Le retournement en Y est le point délicat : le fichier source compte
    Y vers le bas, nos polylignes Y vers le haut, et la feuille composée Y
    vers le bas de nouveau. Deux retournements qui s'annulent, à condition
    de savoir lequel s'applique où.
    """
    sx0, sy0, sx1, sy1 = visuel["boite"]        # emprise DANS LA SOURCE
    px0, py0, px1, py1 = place                  # emprise APRÈS placement
    largeur_s, hauteur_s = sx1 - sx0, sy1 - sy0
    if largeur_s <= 0 or hauteur_s <= 0:
        return ""
    # Le viewBox est en coordonnées SOURCE, qui comptent Y vers le bas :
    # l'emprise y commence donc à la hauteur totale moins le haut.
    haut_source = visuel.get("hauteur", sy1)
    vb_y = haut_source - sy1
    contenu = visuel["contenu"]
    debut = contenu.index("<svg")
    fin_balise = contenu.index(">", debut)
    entete = contenu[debut:fin_balise]
    interieur = contenu[fin_balise + 1:].rsplit("</svg>", 1)[0]

    # Reprendre les DÉCLARATIONS D'ESPACES DE NOMS du fichier source. Un
    # SVG d'Inkscape porte des attributs `sodipodi:` et `inkscape:` que
    # notre feuille ne déclare pas : sans elles, le rendu échoue sur
    # « Namespace prefix sodipodi on namedview is not defined » et la
    # feuille entière est perdue, pas seulement le dessin.
    import re as _re
    espaces = " ".join(m.group(0) for m in
                       _re.finditer(r'xmlns:[\w-]+="[^"]*"', entete))
    return (f'  <svg {espaces} x="{px0 + dx:.3f}" '
            f'y="{page_h - (py1 + dy):.3f}" '
            f'width="{px1 - px0:.3f}" height="{py1 - py0:.3f}" '
            f'viewBox="{sx0:.3f} {vb_y:.3f} {largeur_s:.3f} {hauteur_s:.3f}" '
            f'preserveAspectRatio="none">{interieur}</svg>')


def composer(polylignes, marge=25.0, branche=BRANCHE, epaisseur=1.0,
             bord=10.0, type_repere=2, page=A4, marges=None, visuel=None):
    """Le dessin et ses quatre repères sur une même feuille, en SVG.

    C'est la pièce qui manquait : un motif imprimé AVEC ses repères, pour
    que le traceur retrouve ensuite où il s'est réellement posé. Le banc
    d'essai du 13/08/2026 n'imprimait que les repères, seuls, parce qu'on
    ne savait pas encore si le capteur voyait quoi que ce soit.

    `polylignes` sont en convention machine : millimètres, Y vers le
    haut. `marge` est la distance entre le dessin et l'ANGLE des repères.

    `visuel` fait imprimer le DESSIN D'ORIGINE au lieu de ses polylignes :
    `{"contenu": <svg complet>, "boite": (x0, y0, x1, y1)}`, où la boîte
    est l'emprise des polylignes DANS LE FICHIER SOURCE, en millimètres et
    Y vers le haut — celle que rend `cadre()` sur le résultat de
    `charger()`.

    Sans lui, le composeur redessine les chemins en traits fins et perd
    tout ce qui n'est pas un contour : les aplats, les couleurs, les
    dégradés. Pour un logo en couleur, la feuille sortirait en fil de fer.
    Avec lui, on imprime le fichier tel qu'il est et on ne découpe que ses
    contours.

    `marges` permet quatre valeurs différentes, comme le panneau de
    Graphtec Studio : `(gauche, droite, bas, haut)`. Attention aux axes —
    gauche et droite sont sur la course du CHARIOT, bas et haut sur
    l'AVANCE du média. C'est la convention de la machine, pas celle d'une
    feuille posée sur une table, et les confondre a déjà coûté deux
    essais. `marge` reste le raccourci quand les quatre sont égales.

    `type_repere` change le SENS des angles, pas leur position :

        type 2   les branches vont vers le DESSIN — les repères sont dans
                 la zone de découpe, ce qui laisse la plus grande surface
                 utile
        type 1   les branches vont vers le BORD — les repères entourent la
                 zone de découpe

    Décrits par le sens des branches, et non par la position de l'angle :
    « angles vers l'extérieur » parlait du sommet du L, et se lisait aussi
    bien à l'envers.

    Ce n'est pas un détail d'aspect : la machine cherche la forme réglée
    dans `MARK TYPE`, et un désaccord la fait balayer après une forme
    absente du papier. Le type 1 déborde en outre de `branche` millimètres
    au-delà des angles, ce dont la page tient compte.

    `page` est le FORMAT DU PAPIER, A4 portrait par défaut, et le bloc y
    est centré. Une page taillée sur mesure autour du dessin paraissait
    plus économe, mais elle ne l'était qu'en apparence : l'imprimante
    centre ce qu'elle reçoit, donc deux dessins de tailles différentes
    posaient leurs repères à deux endroits différents du papier, décidés
    par le pilote et connus de personne. Or c'est précisément l'endroit
    des repères sur la feuille qui décide si la tête les trouve. Une page
    fixe rend la chose reproductible. `page=None` retrouve l'ancien
    comportement, pour un format non standard.

    Rend `(svg, infos)`. `infos` porte ce qu'il faudra pour la découpe :
    l'écart à annoncer à la machine, et la position du dessin par rapport
    au premier repère — c'est-à-dire l'offset que le manuel (p. 5-5) dit
    de mesurer, mais qu'on connaît ici par construction puisque c'est nous
    qui posons les deux.
    """
    if not polylignes:
        raise ValueError("aucun dessin à entourer")

    xs = [x for pts, _ in polylignes for x, _ in pts]
    ys = [y for pts, _ in polylignes for _, y in pts]
    x0, y0, x1, y1 = min(xs), min(ys), max(xs), max(ys)

    gauche, droite, bas, haut = marges or (marge, marge, marge, marge)

    # Angles des quatre repères, autour de l'emprise du dessin. `bas` et
    # `haut` bornent l'AVANCE (X machine), `gauche` et `droite` la course
    # du chariot (Y machine).
    ax0, ay0, ax1, ay1 = x0 - bas, y0 - gauche, x1 + haut, y1 + droite
    ecart_x, ecart_y = ax1 - ax0, ay1 - ay0

    if type_repere not in (1, 2):
        raise ValueError("type de repère : 1 ou 2")
    sortant = (type_repere == 1)

    avertissements = []
    if not sortant:
        courtes = [(nom, v) for nom, v in
                   (("gauche", gauche), ("droite", droite),
                    ("bas", bas), ("haut", haut)) if v < branche]
        if courtes:
            detail = ", ".join(f"{nom} {v:g}" for nom, v in courtes)
            avertissements.append(
                f"marge(s) plus courte(s) que les branches ({branche:g} mm) "
                f"— {detail} : les repères vont mordre sur le dessin.")
    if ecart_x < 3 * branche or ecart_y < 3 * branche:
        avertissements.append(
            "dessin très petit devant les repères : la machine peut "
            "confondre deux repères voisins.")

    # L'encombrement du bloc. En type 2 les branches rentrent, donc les
    # angles SONT les points extrêmes. En type 1 elles sortent, et il faut
    # leur faire place — sans quoi les repères seraient rognés.
    debord = branche if sortant else 0.0
    bloc_l = ecart_x + 2*debord
    bloc_h = ecart_y + 2*debord

    if page:
        page_l, page_h = page
        if bloc_l + 2*bord > page_l or bloc_h + 2*bord > page_h:
            avertissements.append(
                f"le bloc fait {bloc_l:.0f} × {bloc_h:.0f} mm et ne tient "
                f"pas sur {page_l:.0f} × {page_h:.0f} mm avec {bord:g} mm "
                f"de bordure : réduire le dessin, la marge, ou changer de "
                f"format.")
        # CENTRÉ sur la page : c'est ce que fait de toute façon le pilote
        # d'impression, autant le décider nous-mêmes et le savoir.
        dx = (page_l - bloc_l) / 2 + debord - ax0
        dy = (page_h - bloc_h) / 2 + debord - ay0
    else:
        page_l, page_h = bloc_l + 2*bord, bloc_h + 2*bord
        dx, dy = bord + debord - ax0, bord + debord - ay0

    def _svg_y(v):
        return page_h - v                    # le SVG compte Y vers le bas

    # Le sens des branches : vers le dessin en type 2, vers l'extérieur
    # en type 1. C'est toute la différence entre les deux formes.
    v = -1 if sortant else +1

    chemins = []
    if visuel and visuel.get("contenu"):
        chemins.append(_poser_visuel(visuel, (x0, y0, x1, y1), dx, dy, page_h))
    for pts in (_coin(ax0, ay0, +v, +v, branche, epaisseur),
                _coin(ax1, ay0, -v, +v, branche, epaisseur),
                _coin(ax0, ay1, +v, -v, branche, epaisseur),
                _coin(ax1, ay1, -v, -v, branche, epaisseur)):
        d = "M " + " L ".join(f"{x+dx:.3f} {_svg_y(y+dy):.3f}" for x, y in pts)
        chemins.append(f'  <path d="{d} Z" fill="#000000" stroke="none"/>')

    if not (visuel and visuel.get("contenu")):
        for pts, ferme in polylignes:
            d = "M " + " L ".join(f"{x+dx:.3f} {_svg_y(y+dy):.3f}"
                                  for x, y in pts)
            if ferme:
                d += " Z"
            chemins.append(f'  <path d="{d}" fill="none" stroke="#000000" '
                           f'stroke-width="0.2"/>')

    svg = ([f'<svg xmlns="http://www.w3.org/2000/svg" width="{page_l:.2f}mm" '
            f'height="{page_h:.2f}mm" viewBox="0 0 {page_l:.3f} {page_h:.3f}">',
            f'  <rect width="{page_l:.3f}" height="{page_h:.3f}" fill="#fff"/>']
           + chemins + ['</svg>'])

    return "\n".join(svg) + "\n", {
        "ecart": (ecart_x, ecart_y),          # avance, chariot — ordre de TB124
        "page": (page_l, page_h),
        # Position du dessin depuis l'angle du repère 1, dans l'ordre
        # machine : avance d'abord, chariot ensuite.
        "origine_dessin": (bas, gauche),
        "marges": (gauche, droite, bas, haut),
        "emprise": (x1 - x0, y1 - y0),
        "type_repere": type_repere,
        # Où l'angle du premier repère tombe sur la FEUILLE. C'est ce qui
        # décide si la tête le trouve : trop près du bord, elle rencontre
        # le bord avant lui.
        "bords": (ax0 + dx, ay0 + dy),
        "avertissements": avertissements,
    }


def tient_dans_la_zone(ecart, zone, premier=None, branche=BRANCHE):
    """Le jeu de repères est-il ATTEIGNABLE par la tête ?

    La question n'est pas de savoir s'il tient sur la feuille : c'est la
    zone que la machine peut balayer qui borne, et elle est plus petite.
    `zone` vient de `OH;`, pour le média réellement chargé.

    `premier` est la position de l'angle du premier repère dans le repère
    de la MACHINE, si on la connaît. Sans elle on suppose le cas le plus
    favorable — le premier repère à l'origine — ce qui donne un
    avertissement optimiste, et c'est dit.

    Écrit le 14/08/2026 après un « HORS SURFACE » qui se calculait :
    premier repère à 34 mm, écart de 225,9 mm, zone utile de 255,9 mm.
    Le repère opposé tombait à 259,9 mm, quatre millimètres hors
    d'atteinte. La machine l'a découvert en s'y cassant le nez ; le
    logiciel pouvait le dire avant d'imprimer la feuille.
    """
    ennuis = []
    ox, oy = premier or (0.0, 0.0)
    for valeur, debut, limite, axe in ((ecart[0], ox, zone[0], "l'avance"),
                                       (ecart[1], oy, zone[1], "le chariot")):
        bout = debut + valeur
        if bout > limite:
            ennuis.append(
                f"sur {axe} : le repère opposé tombe à {bout:.1f} mm alors "
                f"que la machine n'atteint que {limite:.1f} mm — "
                f"{bout - limite:.1f} mm de trop. Réduire la marge de "
                f"{(bout - limite) / 2:.0f} mm au moins, ou le dessin.")
        elif bout > limite - branche:
            ennuis.append(
                f"sur {axe} : le repère opposé est à {limite - bout:.1f} mm "
                f"du bord de la zone utile, moins qu'une branche de repère "
                f"({branche:g} mm). Le capteur risque de manquer de place.")
    if ennuis and premier is None:
        ennuis.append(
            "calculé en supposant le premier repère À L'ORIGINE machine ; "
            "s'il en est écarté, c'est pire d'autant.")
    return ennuis


# ======================================================================
# LE SCAN, PILOTÉ DEPUIS LE PC — À ÉPROUVER
# ======================================================================
#
# La séquence vient de l'analyseur USB, relevée pendant que Graphtec
# Studio lançait une détection. Rejouée depuis Linux, elle fait bien
# CHERCHER la machine — mais aucune détection pilotée par le PC n'a
# encore abouti. Toutes celles qui ont réussi le 13/08/2026 ont été
# lancées au panneau.
#
# Ce n'est donc pas un chemin éprouvé, et il est nommé comme tel.

PREAMBULE = "\x1b.v:\x1b.C10:"
ETAT_RICHE = "\x1b.v:\x1b.C11:"      # voir ETATS, juste dessous
ETAT_SIMPLE = "\x1b.v:\x1b.C1:"      # 8 occupée, 0 libre — trop pauvre ici

# Ce que rend `ESC.C11:`, LU DANS LE FIRMWARE V2.70 le 02/12/2026 (octet
# 0xc491c94 ; voir notes/firmware_ce6000.md). Le 2 manquait ici depuis le
# début : la boucle d'attente ne connaissait que 6 et 10, si bien qu'une
# détection RÉUSSIE aurait attendu jusqu'au bout de la patience sans rien
# dire. Le 2 n'a encore jamais été vu sur la machine — aucune détection
# pilotée par le PC n'a abouti — mais le code qui le pose est sans
# ambiguïté : le moteur de balayage rend 0, l'état passe de 1 à 2.
ETATS = {
    "0": "au repos",
    "1": "elle cherche",
    "2": "repères TROUVÉS",
    "6": "message au panneau, elle attend une touche",
    "10": "échec",
}
TERMINAUX = ("2", "6", "10")


def issue(valeur):
    """« trouve », « echec », « panneau », ou None tant que rien n'est joué."""
    return {"2": "trouve", "10": "echec", "6": "panneau"}.get(valeur)


# Deux trames terminées par CR ont passé, d'août à décembre 2026, pour le
# RÉSULTAT d'un scan. Ce sont des réponses HP-GL (émulation HP 7586), que
# la machine rend à l'identique au repos, sans aucune détection — vérifié
# le 02/12/2026 en posant les deux questions. Elles ne disent rien des
# repères, et sont nommées ici pour ne plus jamais être prises pour autre
# chose.
REPONSES_HPGL = {
    "1,254": "réponse HP-GL à OT;",
    "1,1,0,1,1,1,0,1": "réponse HP-GL à OO;",
}


def nature_de_trame(texte):
    """Dit ce qu'est une trame terminée par CR, quand on le sait."""
    return REPONSES_HPGL.get(texte.strip(), "trame non identifiée")


# `OZ` : trouvée dans le firmware (0x66858), essayée le 02/12/2026. Elle
# répond sans rien faire bouger, par 4, 6 ou 8 nombres finis par un CR —
# `0,0,0,0` au repos. Le tableau qu'elle rend est remis à zéro puis rempli
# par chaque recherche : ce sont TRÈS PROBABLEMENT les positions des
# repères, mais on ne l'a jamais lue après une détection réussie.
QUESTION_POSITIONS = "\x1b.v:OZ\x03"


def positions(reponse):
    """Les nombres d'une réponse à `OZ`, ou [] si ce n'en est pas une."""
    champs = [c.strip() for c in reponse.strip().split(",")]
    try:
        return [int(c) for c in champs]
    except ValueError:
        return []


# Le journal de la machine (`TC2010,9`) dit POURQUOI une détection a
# échoué, là où `ESC.C11:` ne rend que 10. Les trois codes ci-dessous ont
# été relevés sur la machine le 02/12/2026 ; le texte après le code est
# celui qu'elle écrit elle-même.
CAUSES = {
    "E04024": "le capteur ne voit pas assez de contraste : repères trop "
              "pâles ou brillants (il lui faut du toner, pas du feutre), "
              "ou niveau du capteur à recalibrer sur cette matière",
    "E04010": "la tête est sortie de la surface de découpe en cherchant, "
              "côté +X : repère trop près du bord, ou galets trop écartés",
    "E04017": "le repère suivant est attendu hors de la surface : l'écart "
              "annoncé ne tient pas dans la zone utile",
}
ENTREE_RECENTE = 180.0      # secondes : au-delà, l'entrée date d'avant


def cause_echec(texte_journal, recente=ENTREE_RECENTE):
    """La dernière erreur ARMS du journal -> dict, ou None s'il n'y en a pas.

    Le journal est rendu du plus récent au plus ancien, horodaté en temps
    ÉCOULÉ (`-0:04:02` : il y a quatre minutes). Une entrée plus vieille
    que `recente` secondes ne peut pas être celle du scan qu'on vient de
    lancer : elle est rendue quand même, marquée `recente=False`, pour
    qu'on ne prenne pas l'échec d'hier pour celui d'aujourd'hui.
    """
    for ligne in texte_journal.splitlines():
        champs = ligne.split(None, 2)
        if len(champs) < 2 or not champs[1].startswith("E04"):
            continue
        try:
            h, m, s = (int(x) for x in champs[0].lstrip("-").split(":"))
        except ValueError:
            continue
        age = h * 3600 + m * 60 + s
        code = champs[1]
        return {"code": code,
                "message": champs[2].strip() if len(champs) > 2 else "",
                "age": age,
                "recente": age <= recente,
                "explication": CAUSES.get(code, "cause non répertoriée")}
    return None


class Bilan:
    """Ce qu'une détection lancée du PC a donné.

    `issue` : « trouve », « echec », « panneau », ou None si la machine
    n'a jamais atteint un état terminal. `positions` : la réponse à `OZ`
    après une réussite, BRUTE (voir QUESTION_POSITIONS). `cause` : la
    dernière erreur ARMS du journal après un échec. `trames` : ce qui est
    arrivé terminé par CR sans avoir été demandé, en (instant, texte).
    """

    def __init__(self):
        self.etat = None
        self.issue = None
        self.positions = []
        self.cause = None
        self.trames = []
        self.journal = []


def compte_rendu(bilan):
    """Un bilan -> (résumé d'une ligne, texte complet), en clair.

    Tenu hors de l'interface pour pouvoir être éprouvé sans fenêtre : c'est
    ce texte qui, pendant quatre mois, a présenté une réponse HP-GL comme
    le résultat du scan.
    """
    lignes = list(bilan.journal) or ["(la machine n'a rien dit)"]
    if bilan.issue == "trouve":
        resume = "scan : repères trouvés"
        lignes += ["", "REPÈRES TROUVÉS (ESC.C11: = 2)."]
        if bilan.positions:
            lignes += [
                "Réponse à OZ : " + ", ".join(str(p) for p in bilan.positions),
                "À CONFIRMER : ce sont très probablement les positions des "
                "repères, mais cette réponse n'avait jamais été lue après "
                "une réussite. Elle vaut d'être notée."]
        else:
            lignes.append("OZ n'a rien rendu d'exploitable.")
    elif bilan.issue == "echec":
        resume = "scan : échec"
        lignes += ["", "ÉCHEC (ESC.C11: = 10)."]
        c = bilan.cause
        if c is None:
            lignes.append("Le journal de la machine ne porte aucune erreur "
                          "ARMS : la cause n'est pas connue.")
        else:
            resume = f"scan : échec, {c['code']}"
            lignes.append(f"Journal de la machine : {c['code']} "
                          f"{c['message']}")
            lignes.append(f"Autrement dit : {c['explication']}.")
            if not c["recente"]:
                lignes.append(
                    f"ATTENTION : cette entrée date d'il y a "
                    f"{c['age'] // 60} min. Ce n'est peut-être pas l'échec "
                    f"de ce scan-ci.")
    elif bilan.issue == "panneau":
        resume = "scan : la machine attend une touche"
        lignes += ["", "La machine affiche un message et attend une touche "
                       "au panneau (ESC.C11: = 6)."]
    else:
        resume = "scan : pas d'issue"
        lignes += ["", "La machine n'a atteint aucun état final dans le "
                       "délai."]
    if bilan.trames:
        lignes += ["", "Trames reçues sans avoir été demandées :"]
        lignes += [f"  {t:5.1f} s   « {a} » — {nature_de_trame(a)}"
                   for t, a in bilan.trames]
        lignes.append("Aucune n'est le résultat du scan.")
    return resume, "\n".join(lignes)

# `TB55` n'est PAS le numéro du type affiché. C'est une constante à 1 dans
# QUATRE logiciels : Graphtec Studio, Cutting Master 3, VinylMaster (Vinyl
# Express Q160, un Graphtec rebadgé) et le pilote Silhouette — Silhouette
# est fabriqué par Graphtec et parle la même famille TB. L'essai de
# `TB55,2` du 13/08/2026 n'avait donc aucune raison d'aboutir.
#
# Le type est très probablement dans `TB52` : documenté « regmark type »
# côté Silhouette (0 = original, 2 = Cameo), envoyé `TB52,2` par CM3 et par
# VinylMaster pour un repère « AutoMark 20x1 », et `TB52,1` par Studio sur
# une machine réglée MARK TYPE=2 — le désaccord qui fait balayer après une
# forme absente. Relevé le 03/09/2026, voir notes/protocole_arms.md.
TB55_DOUTEUX = ("TB55 vaut 1 partout : Studio, Cutting Master 3, "
                "VinylMaster, Silhouette. Ce champ ne porte pas le type "
                "de repère ; c'est TB52 qui le porte, très probablement.")

# `TB57` est le seul paramètre dont un binaire officiel dise qu'il porte
# un mode — `AccumPCode_TB57_MODE` dans Cutting Master 3 — et il n'y
# figure pas parmi les chaînes constantes, donc il est construit à
# l'exécution. C'est le candidat qui reste, et celui qu'on n'a jamais
# essayé : on envoie `TB57,1,1` depuis le début sans savoir ce que ça
# demande.
TB57_PORTE_UN_MODE = True


class Ecoute:
    """Un tampon unique, découpé en trames, qui ne jette RIEN.

    DEUX SORTES DE TRAMES, et c'est la découverte du 13/08/2026 :

        ...\x03   une RÉPONSE à une question qu'on a posée
        ...\r     une trame HP-GL, ou qu'on n'a pas demandée

    CORRIGÉ LE 02/12/2026. On a cru d'août à décembre que le résultat d'un
    scan était une « annonce » poussée, parce que `1,254` était arrivée
    sans question pendant une recherche. C'est la réponse HP-GL à `OT;`,
    que la machine rend à l'identique au repos (voir REPONSES_HPGL). Le
    résultat d'un scan se LIT : l'état par `ESC.C11:`, la cause d'un
    échec dans le journal, les positions très probablement par `OZ`.

    Ce qui reste vrai, et que cette classe garde : rien de ce qui arrive
    ne doit être jeté en silence. Une première version purgeait le tampon
    avant chaque question — l'instrument détruisait ce qu'il mesurait.
    Le nom `annonces` est resté à la liste de ces trames.

    LE PIÈGE INVERSE, payé le même jour. Le vidage `TC2009,5` est un bloc
    de deux cents lignes **séparées par des CR** et terminé par un seul
    ETX. Une version qui coupait sur les CR sans regarder plus loin a
    donc rapporté deux cents annonces là où il n'y en avait aucune —
    l'instrument mentait dans l'autre sens.

    D'où la règle : **un bloc qui contient un ETX est UNE réponse**,
    quels que soient les CR qu'il porte. Ne sont des annonces que les
    trames terminées par CR sans ETX derrière.

    Cette classe ne sert qu'aux questions à réponse COURTE — les états,
    les lectures `TB`. Le vidage passe par `etat_machine`, qui sait le
    lire d'une pièce.
    """

    def __init__(self, fd, journal=None):
        self.fd = fd
        self.reste = b""
        self.annonces = []
        self.journal = journal if journal is not None else []

    def _avaler(self, delai=0.05):
        prets, _, _ = select.select([self.fd], [], [], delai)
        if not prets:
            return False
        try:
            morceau = os.read(self.fd, 64)
        except BlockingIOError:
            return False
        if not morceau:
            return False
        self.reste += morceau
        return True

    def _noter(self, texte, depart):
        texte = texte.strip()
        if texte:
            self.annonces.append((time.monotonic() - depart, texte))
            self.journal.append(f"annonce : « {texte} »")

    def recolter(self, depart=0.0):
        """Vide le tampon en l'absence de question. Rien n'est jeté en
        silence : ce qui porte un ETX est une réponse en retard, le reste
        est du non-sollicité."""
        while True:
            i_etx = self.reste.find(b"\x03")
            if i_etx >= 0:
                bloc, self.reste = self.reste[:i_etx], self.reste[i_etx + 1:]
                lignes = bloc.decode("ascii", "replace").strip()
                self.journal.append(
                    f"réponse en retard, ignorée ({len(lignes)} caractères)")
                continue
            i_cr = self.reste.find(b"\r")
            if i_cr < 0:
                return
            trame, self.reste = self.reste[:i_cr], self.reste[i_cr + 1:]
            self._noter(trame.decode("ascii", "replace"), depart)

    def demander(self, question, depart=0.0, delai=1.0):
        """Pose une question COURTE et rend sa réponse.

        Ce qui traînait avant la question est récolté ; ce qui arrive
        ensuite, terminé par CR et avant l'ETX, est gardé comme trame non
        demandée — c'est ainsi que « 1,254 » est apparu.
        """
        self._avaler(0.0)
        self.recolter(depart)
        conditions._ecrire(self.fd, question)
        limite = time.monotonic() + delai
        while time.monotonic() < limite:
            self._avaler()
            i_etx = self.reste.find(b"\x03")
            if i_etx < 0:
                continue
            bloc, self.reste = self.reste[:i_etx], self.reste[i_etx + 1:]
            *avant, reponse = bloc.split(b"\r")
            for trame in avant:
                self._noter(trame.decode("ascii", "replace"), depart)
            return reponse.decode("ascii", "replace").strip()
        return ""

    def demander_cr(self, question, depart=0.0, delai=2.0):
        """Pose une question dont la réponse finit par un CR, sans ETX.

        C'est le cas de `OZ` et des questions HP-GL. Ce qui traînait est
        récolté AVANT d'écrire, pour que la première trame à CR qui suit
        soit bien la réponse et non un reste.
        """
        self._avaler(0.0)
        self.recolter(depart)
        conditions._ecrire(self.fd, question)
        limite = time.monotonic() + delai
        while time.monotonic() < limite:
            self._avaler()
            i_cr = self.reste.find(b"\r")
            if i_cr < 0:
                continue
            trame, self.reste = self.reste[:i_cr], self.reste[i_cr + 1:]
            return trame.decode("ascii", "replace").strip()
        return ""

    def guetter(self, depart=0.0, duree=0.3):
        """N'interroge rien : écoute seulement."""
        limite = time.monotonic() + duree
        while time.monotonic() < limite:
            self._avaler()
            self.recolter(depart)


def sequence_scan(ecart_x, ecart_y, branche=BRANCHE, epaisseur=1.0,
                  type_repere=2, tb57=(1, 1), tb50=None, queue=False):
    """Les commandes `TB` d'une détection, dans l'ordre de la capture.

    Les valeurs qui portent une cote sont CALCULÉES à partir des
    millimètres, jamais recopiées de la capture : un chiffre recopié
    vieillit. `TB51,800` vaut 800 parce que 20 mm font 800 unités, pas
    parce qu'on l'a lu quelque part.

    `ecart_x` est l'axe d'AVANCE, `ecart_y` celui du chariot — l'ordre de
    `TB124` dans la capture du 13/08/2026.

    `tb57` est le seul paramètre dont on sache qu'il porte un MODE, et le
    seul qu'on n'ait jamais fait varier. Le binaire de Cutting Master 3
    nomme une routine `AccumPCode_TB57_MODE`, et `TB57` n'y figure pas
    parmi les chaînes constantes : il est donc construit à l'exécution,
    ses valeurs changent selon ce qu'on demande. Voir
    `notes/cutting_master_3.md`.

    `type_repere` part dans **`TB52`** depuis le 03/09/2026, et plus dans
    `TB55`. `TB55,1` est une CONSTANTE dans Studio, CM3, VinylMaster et le
    pilote Silhouette ; `TB52` est documenté « type de repère » chez
    Silhouette, et vaut 2 chez CM3 et VinylMaster pour un repère de type
    2 — là où la capture de Studio envoyait `TB52,1` à une machine réglée
    MARK TYPE=2. Le défaut est 2, celui de la machine de l'atelier.

    Hypothèses non éprouvées, par recoupement avec les paramètres de
    travail de CM3 (`registration_mark_arrays 1,1`,
    `registration_mark_array_block_spacing 0,0`) : `TB57` = nombre de
    blocs de repères en X et Y (mode segment), `TB54` = espacement entre
    blocs, `TB59` = correction des distances entre repères. Voir
    notes/protocole_arms.md.
    """
    u = UNITES_PAR_MM
    tete = [f"TB50,{tb50}", "TB50,0"] if tb50 is not None else []
    fin = ["TB123", "TB23"] if queue else []
    return (["TB99"] + tete + [
        f"TB57,{tb57[0]},{tb57[1]}", "TB59,0,0", f"TB52,{type_repere}",
        # Bridé à ce que la machine sait déclarer. Des branches plus
        # longues se justifient SUR LE PAPIER — elle en trouve alors plus
        # que prévu là où elle regarde — mais lui annoncer 30 mm quand sa
        # plage s'arrête à 20 revient à lui demander l'impossible.
        f"TB51,{round(min(branche, BRANCHE_MAX_DECLAREE) * u)}",
        f"TB53,{round(epaisseur * u)}",
        "TB55,1",
        "TB54,0,0",
        f"TB124,{round(ecart_x * u)},{round(ecart_y * u)}",
    ] + fin + ["TB99"])


def scanner(ecart_x, ecart_y, branche=BRANCHE, epaisseur=1.0,
            type_repere=2, periph=None, patience=90.0, journal=None,
            tb57=(1, 1), depart=None, tb50=None, queue=False,
            depart_avant_declenchement=False):
    # `type_repere` part dans `TB52` (voir sequence_scan). Réglable et non
    # deviné : l'essai `TB52,2` sur une feuille de type 2 reste à faire.
    """Lance une détection depuis le PC. NON ÉPROUVÉ — voir l'en-tête.

    `depart_avant_declenchement` place le déplacement ENTRE les paramètres
    et le `TB99` final, au lieu d'avant toute la séquence. C'est l'ordre
    du panneau, décrit par Christophe le 14/08/2026 : la machine prend ses
    paramètres, PUIS demande de positionner, PUIS part sur [ENTER]. Le
    second `TB99` est très probablement ce [ENTER].

    `depart` amène la POINTE de l'outil en (x, y) millimètres avant de
    lancer la séquence. C'est ce que le panneau fait faire à la main —
    « positionnez le chariot dans la zone de détection du 1er repère » —
    et c'est la seule chose que notre code n'ait jamais faite, en
    automatique comme en manuel. Sans elle la machine cherche depuis là
    où elle dort, et rencontre le bord de la feuille avant le repère.

    Rend un `Bilan` : l'issue lue dans `ESC.C11:`, puis, sur le MÊME
    descripteur, les positions (`OZ`) après une réussite ou la cause dans
    le journal de la machine après un échec. Voir `conclure`.
    """
    journal = journal if journal is not None else []
    fd = os.open(periph or conditions.PERIPH, os.O_RDWR | os.O_NONBLOCK)
    depart_t = time.monotonic()
    ecoute = Ecoute(fd, journal)
    try:
        # Ce qui dort dans le tampon vient du coup précédent : un scan
        # lancé au panneau y laisse parfois son annonce, qui attend un
        # lecteur. On la ramasse au lieu de la jeter.
        ecoute.guetter(depart_t, 0.5)

        libre = ecoute.demander(ETAT_SIMPLE, depart_t)
        if libre not in ("0", ""):
            journal.append(f"la machine n'est pas libre (C1 = {libre}) — "
                           f"le scan risque de ne pas partir")

        def aller():
            # Le déplacement passe par HP-GL, sur le MÊME descripteur :
            # rouvrir le périphérique rendrait la machine muette.
            dx, dy = round(depart[0] * UNITES_PAR_MM), \
                round(depart[1] * UNITES_PAR_MM)
            conditions._ecrire(fd, f"SP1;PU{dx},{dy};")
            # ATTENDRE QU'ELLE SOIT ARRIVÉE, et non un délai fixe. Deux
            # essais identiques du 14/08/2026 ont donné 4,8 s et 7,6 s de
            # recherche : avec une attente aveugle de 1,5 s, le scan
            # partait pendant que le chariot roulait encore, et la vraie
            # position de départ dépendait d'où il venait.
            t0 = time.monotonic()
            while time.monotonic() - t0 < 20.0:
                if ecoute.demander(ETAT_SIMPLE, depart_t, delai=0.5) == "0":
                    break
                time.sleep(0.2)
            arrivee = time.monotonic() - t0
            journal.append(f"tête amenée à {depart[0]:g} ; {depart[1]:g} mm "
                           f"— immobile après {arrivee:.1f} s")

        if depart and not depart_avant_declenchement:
            aller()

        conditions._ecrire(fd, PREAMBULE)
        conditions._ecrire(fd, PREAMBULE)
        sequence = sequence_scan(ecart_x, ecart_y, branche, epaisseur,
                                 type_repere, tb57, tb50, queue)
        # Le DERNIER TB99 est très probablement le déclencheur — l'écran
        # du panneau demande de positionner juste avant son équivalent,
        # la touche ENTER.
        for commande in sequence[:-1]:
            conditions._ecrire(fd, f"\x1b.v:{commande}\x03")
        if depart and depart_avant_declenchement:
            aller()
        conditions._ecrire(fd, f"\x1b.v:{sequence[-1]}\x03")

        bilan = Bilan()
        bilan.journal = journal
        precedent, cherche = None, False
        while time.monotonic() - depart_t < patience:
            valeur = ecoute.demander(ETAT_RICHE, depart_t, delai=0.6)
            if valeur != precedent:
                t = time.monotonic() - depart_t
                journal.append(f"{t:5.1f} s  C11 = {valeur or '?'}  "
                               f"{ETATS.get(valeur, '')}")
                precedent = valeur
            if valeur == "1":
                cherche = True
            if cherche and valeur in TERMINAUX:
                # Ce qui arrive encore est ramassé AVANT de conclure : la
                # lecture du journal vide le tampon, et jetterait le reste.
                ecoute.guetter(depart_t, 2.0)
                conclure(bilan, valeur, ecoute, depart_t)
                break
            ecoute.guetter(depart_t, 0.3)

        if not cherche:
            journal.append("elle n'a jamais cherché : machine occupée, ou "
                           "réglages du panneau incompatibles avec le gabarit")
        bilan.trames = list(ecoute.annonces)
        return bilan
    finally:
        os.close(fd)


def conclure(bilan, valeur, ecoute, depart=0.0,
             lire_journal=etat_machine.lire_journal):
    """Complète un bilan une fois l'état terminal atteint.

    Tout passe par le descripteur que l'écoute tient déjà : refermer et
    rouvrir rendrait la machine muette (règle n° 1 du dépôt).

    Après une RÉUSSITE, on demande `OZ`. Après un ÉCHEC, on lit le journal
    — et seulement là : c'est une grosse lecture, inutile quand tout va
    bien. Si la machine ne répond pas (elle peut attendre une touche au
    panneau), on le dit au lieu de conclure à un journal vide : un journal
    muet et un journal sans erreur ne sont pas la même chose.
    """
    bilan.etat = valeur
    bilan.issue = issue(valeur)
    if bilan.issue == "trouve":
        reponse = ecoute.demander_cr(QUESTION_POSITIONS, depart)
        bilan.positions = positions(reponse)
        bilan.journal.append(f"OZ -> « {reponse} »" if reponse
                             else "OZ est restée sans réponse")
    elif bilan.issue == "echec":
        try:
            texte = lire_journal(fd=ecoute.fd)
        except Exception as e:
            bilan.journal.append(f"journal illisible : {e}")
            return bilan
        if not texte.strip():
            bilan.journal.append("le journal de la machine est resté muet "
                                 "— elle attend peut-être une touche")
            return bilan
        bilan.cause = cause_echec(texte)
    return bilan


def marche_a_suivre(type_gabarit=2):
    """Les étapes, dans l'ordre où elles ont fini par marcher."""
    g = GABARITS.get(type_gabarit, GABARITS[2])
    etapes = [
        f"Imprimer {g['fichier']} À L'ÉCHELLE 1. Sa page fait "
        f"{PAGE[0]:g} × {PAGE[1]:g} mm et NON de l'A4 : toute « mise à "
        f"l'échelle » ou « ajuster à la page » fausse la géométrie.",
        "Vérifier au pied à coulisse qu'une branche fait bien "
        f"{BRANCHE:g} mm avant de charger.",
        "Charger la feuille et attendre READY.",
        "Détecter au panneau : [PAUSE/MENU] > [2] ARMS > "
        "[1] LECT. AUTO REPERES.",
        "Envoyer la découpe en mode repérage, pour que IN; ne soit pas "
        "émis — il effacerait l'origine que la détection vient de poser.",
    ]
    if g["chute"]:
        x, y = g["chute"]
        etapes.append(
            f"Repère : le centre des quatre repères tombe à {x:g} ; {y:g} mm "
            f"de l'origine posée par la détection (mesuré le 13/08/2026).")
    return etapes


if __name__ == "__main__":
    import sys
    try:
        lus = lire()
    except Exception as e:                              # pragma: no cover
        sys.exit(f"lecture impossible : {e}")
    print("Réglages ARMS de la machine :\n")
    for libelle, _, valeur in lus:
        print(f"  {libelle:<28} {valeur}")
    ennuis = desaccords(lus)
    print()
    if ennuis:
        print("À CORRIGER avant de scanner :")
        for e in ennuis:
            print(f"  • {e}")
    else:
        print("Rien à signaler du côté des réglages.")
    print("\nMarche à suivre :")
    for i, etape in enumerate(marche_a_suivre(), 1):
        print(f"  {i}. {etape}")
