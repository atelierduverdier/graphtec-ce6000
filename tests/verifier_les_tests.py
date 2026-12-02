#!/usr/bin/env python3
"""Casse exprès ce que les tests surveillent, et vérifie qu'ils le voient.

Une suite qui passe ne prouve rien : elle peut très bien ne rien
surveiller. Le 11/08/2026 a produit CINQ détecteurs successifs qui
annonçaient « aucune erreur » sur des séquences qui en produisaient —
l'un comptait un journal vide comme zéro, l'autre comptait les entrées
d'un tampon circulaire dont le total ne peut pas bouger, un troisième
polluait ce qu'il mesurait. Aucun n'avait été éprouvé avant de servir.

Ce programme éprouve. Pour chaque propriété : on introduit la faute EN
MÉMOIRE, on lance le test qui la surveille, et on exige qu'il échoue. Un
test qui passe malgré la faute est un test qui ne sert à rien, et c'est
signalé comme tel.

    python3 tests/verifier_les_tests.py
"""

import os
import sys

RACINE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, RACINE)
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import materiaux                                             # noqa: E402
import arms
import contour
import mosaique
import roles                                              # noqa: E402
import svg2hpgl as noyau                                     # noqa: E402
import preparer_planche as prep                              # noqa: E402
import test_traceur as T                                     # noqa: E402
import test_preparer_planche as PP                           # noqa: E402

# Les tests d'interface s'éprouvent aussi. Ils prennent une fenêtre en
# argument et demandent Qt ; elle n'est construite que si un cas en
# réclame une, pour que ce programme reste lançable sans écran.
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
import test_pupitre as P                                     # noqa: E402

_FENETRE = [None]


def fenetre():
    if _FENETRE[0] is None:
        from PySide6.QtWidgets import QApplication
        import pupitre
        QApplication.instance() or QApplication([])
        _FENETRE[0] = pupitre.Pupitre()
    return _FENETRE[0]


def sans_arrondi(points):
    """La faute : des coordonnées décimales au lieu d'unités entières."""
    return [(x * noyau.UNITES_PAR_MM, y * noyau.UNITES_PAR_MM)
            for x, y in points]


def une_seule_croix(rect, voisins, dessin=None, taille=8.0):
    """La faute d'origine : une croix par raccord, donc l'angle libre."""
    x0, y0, x1, y1 = rect
    croix = []
    for bord, autre in voisins:
        if bord in ("droite", "gauche"):
            cx = (x1 + autre) / 2.0 if bord == "droite" else (x0 + autre) / 2.0
            cy = (y0 + y1) / 2.0
        else:
            cy = (y1 + autre) / 2.0 if bord == "haut" else (y0 + autre) / 2.0
            cx = (x0 + x1) / 2.0
        h = taille / 2.0
        croix.append(([(cx - h, cy), (cx + h, cy)], False))
        croix.append(([(cx, cy - h), (cx, cy + h)], False))
    return croix


def passages_a_l_endroit(polylignes, outil=1, force=None, passages=1):
    """La faute : repasser depuis le DÉPART, donc lever et revenir."""
    lignes = ["IN;"]
    if force:
        lignes.append(f"FS{force};")
    lignes.append(f"SP{outil};")
    for points, _ in polylignes:
        couples = noyau.en_unites(points)
        if len(couples) < 2:
            continue
        for _ in range(max(1, passages)):
            lignes += noyau._grouper("PU", couples[:1])
            lignes += noyau._grouper("PD", couples[1:])
    lignes += ["PU0,0;", "SP0;"]
    return "\n".join(lignes) + "\n", 0


def croix_sur_la_tuile(rect, voisins, dessin=None, taille=8.0):
    """La faute : se caler sur la tuile en ignorant l'emprise du dessin."""
    return _VRAIS["reperes"](rect, voisins, None, taille)


_VRAIS = {"en_unites": noyau.en_unites,
          "reperes": mosaique.reperes,
          "en_hpgl": noyau.en_hpgl,
          "MATERIAUX": dict(materiaux.MATERIAUX),
          "desaccords": arms.desaccords,
          "PAGE": arms.PAGE,
          "A4": arms.A4,
          "composer": arms.composer,
          "contour": contour.contour,
          "sequence_scan": arms.sequence_scan,
          "tient_dans_la_zone": arms.tient_dans_la_zone,
          "reperes_arms": roles.reperes_arms,
          "TOLERANCE_COULEUR": roles.TOLERANCE_COULEUR,
          "TOLERANCE": contour.TOLERANCE,
          "recolter": arms.Ecoute.recolter,
          "UNITES_PAR_MM": arms.UNITES_PAR_MM}


def zone_verifiee_sans_le_premier_repere():
    """La faute : ne comparer l'écart qu'à la taille de la zone.

    225,9 tient dans 255,9, et 148,8 tient dans 174,4 — donc rien à
    signaler, en apparence. C'est faux : les repères ne partent pas de
    l'origine, et le cas réel du 14/08/2026 débordait des DEUX côtés.
    """
    def sans_origine(ecart, zone, premier=None, branche=arms.BRANCHE):
        return [f"écart {ecart} plus grand que la zone {zone}"] \
            if ecart[0] > zone[0] or ecart[1] > zone[1] else []
    arms.tient_dans_la_zone = sans_origine


def tb57_fige_dans_la_sequence():
    """La faute : recopier TB57,1,1 de la capture au lieu de le paramétrer.

    C'est l'état d'avant le 14/08/2026, et le défaut ne se voit sur aucun
    scan : la séquence part, la machine cherche. Il se voit seulement à ce
    qu'on ne peut RIEN essayer.
    """
    vraie = _VRAIS["sequence_scan"]

    def figee(ecart_x, ecart_y, branche=arms.BRANCHE, epaisseur=1.0,
              type_repere=1, tb57=(1, 1)):
        return vraie(ecart_x, ecart_y, branche, epaisseur, type_repere, (1, 1))
    arms.sequence_scan = figee


def repere_reconnu_a_sa_seule_boite():
    """La faute tentante : reconnaître un repère à son encombrement.

    Un carré de 20 mm passerait alors pour un repère et serait écarté de
    la découpe, sans le moindre message.
    """
    def sur_la_boite(polylignes, branche=20.0, epaisseur=1.0, tolerance=0.5):
        trouves = set()
        for i, (points, ferme) in enumerate(polylignes):
            xs = [x for x, _ in points]
            ys = [y for _, y in points]
            if (ferme and abs((max(xs) - min(xs)) - branche) < tolerance
                    and abs((max(ys) - min(ys)) - branche) < tolerance):
                trouves.add(i)
        return trouves
    roles.reperes_arms = sur_la_boite


def rouge_qui_cesse_d_etre_du_rouge():
    """La faute : exiger un rouge EXACT, que peu de logiciels exportent."""
    roles.TOLERANCE_COULEUR = 0.001


def contour_reduit_a_sa_boite_englobante():
    """La faute : le raccourci qui vient à l'esprit — un rectangle autour.

    L'emprise serait juste, le retrait aussi sur les côtés. Une étoile y
    perdrait ses creux, et l'autocollant ne serait plus une étoile.
    """
    def boite(polylignes, retrait=3.0, **reste):
        xs = [x for pts, _ in polylignes for x, _ in pts]
        ys = [y for pts, _ in polylignes for _, y in pts]
        x0, y0 = min(xs) - retrait, min(ys) - retrait
        x1, y1 = max(xs) + retrait, max(ys) + retrait
        return [([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)], True)]
    contour.contour = boite


def tolerance_de_contour_trop_grossiere():
    """La faute : laisser la valeur par défaut de Clipper, 543 points."""
    contour.TOLERANCE = 0.25


def feuille_dont_la_marge_ne_vaut_que_d_un_cote():
    """La faute : poser les repères sans compter la marge des deux côtés.

    L'impression paraîtrait juste — les repères entourent bien le dessin.
    C'est à la DÉCOUPE que tout glisserait, d'une marge entière.
    """
    vrai = _VRAIS["composer"]

    def composer_bancal(polylignes, marge=25.0, **reste):
        svg, infos = vrai(polylignes, marge=marge, **reste)
        ax, ay = infos["ecart"]
        infos["ecart"] = (ax - marge, ay - marge)
        return svg, infos
    arms.composer = composer_bancal


def purge_muette_qui_jette_les_annonces():
    """La faute d'origine : jeter le tampon au lieu de le regarder.

    C'est le code d'avant le 13/08/2026. Il ne se voit sur AUCUNE
    réponse — seulement sur l'annonce du scan, qui disparaît sans laisser
    de trace. Treize captures pour s'en apercevoir.
    """
    def recolter_en_jetant(self, depart=0.0):
        self.reste = b""
    arms.Ecoute.recolter = recolter_en_jetant


def annonces_decoupees_sur_les_CR_sans_voir_l_ETX():
    """La faute INVERSE, payée le même jour : deux cents fausses annonces
    tirées des lignes d'un unique vidage de configuration."""
    def recolter_naif(self, depart=0.0):
        while b"\r" in self.reste:
            i = self.reste.find(b"\r")
            trame, self.reste = self.reste[:i], self.reste[i + 1:]
            self._noter(trame.decode("ascii", "replace"), depart)
        self.reste = b""
    arms.Ecoute.recolter = recolter_naif


def unites_desaccordees():
    """La faute : changer 40 d'un côté sans l'autre. Le piège VERSION."""
    arms.UNITES_PAR_MM = 50


def arms_qui_ne_compare_pas_les_types():
    """La faute : lire les réglages sans les confronter au gabarit.

    C'est l'état de la journée du 13/08/2026 — le renseignement était
    disponible, personne ne le rapprochait de la feuille employée.
    """
    arms.desaccords = lambda lus, type_gabarit=2, branche=arms.BRANCHE: []


def a4_dans_l_ordre_du_papier():
    """La faute : écrire A4 = (210, 297) parce qu'un A4 « fait 210×297 ».

    L'avance court sur les 297. Avec l'ordre du papier, un dessin un peu
    long met ses repères hors de la feuille — et l'impression paraît
    normale, c'est la détection qui échoue ensuite.
    """
    arms.A4 = (210.0, 297.0)


def gabarit_officiel_arrondi_a_l_a4():
    """La faute : « corriger » 208,8 x 296,3 en 210 x 297, ça y ressemble."""
    arms.PAGE = (210.0, 297.0)


def reperage_qui_reinitialise_quand_meme():
    """La faute : ignorer l'option et émettre IN; dans tous les cas.

    C'est exactement l'état du code avant le 13/08/2026, et le défaut ne
    se voit sur AUCUN travail ordinaire — seulement sur une feuille déjà
    repérée, où il fait rater la découpe sans rien dire.
    """
    def toujours_initialiser(polylignes, outil=1, force=None, passages=1,
                             reperage=False):
        return _VRAIS["en_hpgl"](polylignes, outil, force, passages, False)
    noyau.en_hpgl = toujours_initialiser


_vraies = {}


def echelles_non_accordees():
    """La faute vue le 14/08/2026 : les champs rétablis, pas les facteurs.

    `_poser_reglages` travaille en silence pour que les champs ne se
    répondent pas ; le silence coupait du même coup le calcul de
    `ech_x`/`ech_y`. Un projet rouvert affichait 150 x 40 mm et découpait
    100 x 50 — le défaut ne se voyait pas dans l'interface.
    """
    import pupitre
    _vraies["accorder"] = pupitre.Pupitre._accorder_echelles
    pupitre.Pupitre._accorder_echelles = lambda self, echelles=None: None


def molette_non_protegee():
    """La faute : ne protéger que les widgets NÉS AVANT le balayage."""
    import pupitre
    _vraies["molette"] = pupitre.Pupitre._proteger_de_la_molette
    pupitre.Pupitre._proteger_de_la_molette = lambda self, *a: None


def visuel_transforme_dans_l_ordre_du_pipeline():
    """La faute : écrire rotation puis miroir comme le fait le pipeline.

    Les transformations d'un pinceau Qt agissent sur le REPÈRE : la
    dernière écrite s'applique la première au contenu. Écrites dans
    l'ordre du pipeline, quatre combinaisons sur seize posaient l'image
    de travers — et une image de travers fait valider un placement faux.
    """
    import pupitre
    _vraies["visuel"] = pupitre.Apercu._peindre_visuel
    vrai = _vraies["visuel"]

    def a_l_envers(self, p, pt):
        rot, (mx, my) = self.rotation % 360, self.miroirs
        if not (rot and (mx or my)):
            return vrai(self, p, pt)
        self.rotation, self.miroirs = 0, (False, False)
        try:
            from PySide6.QtCore import QRectF
            rendu = self._rendu_visuel()
            if rendu is None or not self.place:
                return
            x0, y0, x1, y1 = self.place
            rect = QRectF(pt(x0, y1), pt(x1, y0))
            centre = rect.center()
            p.save()
            p.setOpacity(0.75)
            p.translate(centre)
            p.rotate(rot)                      # ordre du pipeline : faux
            p.scale(-1.0 if mx else 1.0, -1.0 if my else 1.0)
            p.translate(-centre.x(), -centre.y())
            if rot in (90, 270):
                rect = QRectF(centre.x() - rect.height() / 2,
                              centre.y() - rect.width() / 2,
                              rect.height(), rect.width())
            rendu.render(p, rect)
            p.restore()
        finally:
            self.rotation, self.miroirs = rot, (mx, my)

    pupitre.Apercu._peindre_visuel = a_l_envers


def reconnaissance_de_repere_figee_a_20():
    """La faute : reconnaître les repères à une longueur figée."""
    vrai = roles.reperes_arms
    _vraies["reperes"] = vrai
    roles.reperes_arms = (
        lambda polylignes, branche=20.0, epaisseur=1.0, tolerance=0.5:
        vrai(polylignes, 20.0, epaisseur, tolerance))


def desaccord_de_taille_symetrique():
    """La faute : dire la même chose des deux sens du désaccord.

    La version d'avant comparait les deux tailles sans regarder LAQUELLE
    est la plus grande, et annonçait dans les deux cas que la machine
    s'arrêterait sur le bord de la feuille.
    """
    vrai = arms.desaccords
    _vraies["desaccords"] = vrai

    def symetrique(reglages_lus, type_gabarit=2, branche=arms.BRANCHE):
        lu = {cle: valeur for _l, cle, valeur in reglages_lus}
        ennuis = [e for e in vrai(reglages_lus, type_gabarit, branche)
                  if "MARK SIZE" not in e and "branches de" not in e]
        taille = arms._nombre(lu.get("MARK SIZE"))
        if taille is not None and abs(taille - branche) > 0.05:
            ennuis.append(
                f"MARK SIZE vaut {taille:g} mm et les branches font "
                f"{branche:g} mm : elle s'arrêtera sur le premier contraste "
                f"venu — le bord de la feuille.")
        return ennuis

    arms.desaccords = symetrique


def apercu_impression_par_qsvgrenderer():
    """La faute d'origine : rendre l'aperçu avec le moteur SVG de Qt.

    Il s'annonce valide et laisse tomber le `<svg>` imbriqué qui porte le
    motif — la page sort avec ses seuls repères.
    """
    import pupitre
    _vraies["rendre"] = pupitre._PageRendue._rendre

    def par_qt(svg, page_mm):
        from PySide6.QtGui import QImage, QPainter
        from PySide6.QtSvg import QSvgRenderer
        from PySide6.QtCore import QRectF
        from PySide6.QtGui import QColor
        rendu = QSvgRenderer(svg.encode("utf-8"))
        if not rendu.isValid():
            return None, "SVG invalide"
        pl, ph = page_mm
        largeur = 1400
        image = QImage(largeur, int(largeur * ph / pl), QImage.Format_RGB32)
        image.fill(QColor("white"))
        p = QPainter(image)
        rendu.render(p, QRectF(0, 0, image.width(), image.height()))
        p.end()
        return image, None

    pupitre._PageRendue._rendre = staticmethod(par_qt)


def tb51_non_bride():
    """La faute introduite le 14/08/2026 : annoncer la vraie longueur."""
    _vraies["branche_max"] = arms.BRANCHE_MAX_DECLAREE
    arms.BRANCHE_MAX_DECLAREE = 1e9


def vitesse_de_detection_ignoree():
    """La faute d'origine : ne pas lire SENSING SPEED du tout."""
    _vraies["utiles"] = list(arms.UTILES)
    arms.UTILES = [c for c in arms.UTILES if c[0] != "SENSING SPEED"]


def rainage_devenu_coupe():
    """La faute : « corriger » la force 2 du canson en la croyant fautive."""
    for nom, m in materiaux.MATERIAUX.items():
        if m.get("usage") == "rainer":
            m["force"] = 20


# La vraie méthode, gardée avant toute casse : la remettre après coup
# suppose de l'avoir prise intacte.
def _vraie_methode():
    import pupitre
    return pupitre.Pupitre._accorder_echelles


# --- preparation d'une planche pour la plume (25-26/08/2026) -------------
# `preparer_planche` a ses propres proprietes ; elles s'eprouvent comme les
# autres. Les vraies fonctions sont prises AVANT toute casse.
_VRAIS_PREP = {"nettoyer": prep.nettoyer,
               "retirer_caches_confondus": prep.retirer_caches_confondus,
               "pointiller_traits": prep.pointiller_traits,
               "vectoriser_textes": prep.vectoriser_textes,
               "convertir_formes": prep.convertir_formes,
               "_ne_peint_rien": prep._ne_peint_rien,
               "largeur_osifont": prep.Osifont.largeur,
               "largeur_hershey": prep.Hershey.largeur}


def textes_laisses_tels_quels(racine, fonte):
    """La faute d'origine : svg2hpgl IGNORE les <text>, le cartouche ne se
    tracait pas."""
    return 0


def formes_laissees_telles_quelles(racine):
    """Les 430 <rect> d'un tableau de debit restaient invisibles au trace."""
    return 0


def tout_est_peint(el):
    """Plus de filtre : le rect de page en fill:none;stroke:none redevient
    un rectangle de 210 x 297 trace a la plume."""
    return False


def largeur_sans_ancrage(self, texte, taille):
    """Une largeur nulle ramene middle et end sur start : le titre centre
    part en biais."""
    return 0.0


def doublons_caches_conserves(racine, tol=0.02):
    """La faute d'origine : le contour reste trace DEUX fois, et la plume
    repasse dessus pour rien."""
    return 0


def pointille_laisse_en_style(racine, tol=0.05):
    """La faute d'origine : le motif reste un STYLE, que svg2hpgl ne lit
    pas — la ligne cachee sort en trait continu a la plume."""
    return 0


def nettoyage_qui_garde_les_commentaires(source, destination, fonte=None):
    """TechDraw ecrit quatre commentaires par planche et l'extension Hershey
    d'Inkscape mourait dessus : un flux qui les garde rouvre la panne."""
    from lxml import etree as _et
    arbre = _et.parse(source)                      # commentaires conserves
    racine = arbre.getroot()
    fonte = fonte or prep.Osifont()
    textes = prep.vectoriser_textes(racine, fonte)
    formes = prep.convertir_formes(racine)
    arbre.write(destination, xml_declaration=True, encoding="utf-8")
    return 0, textes, formes


def hershey_a_la_chasse_de_l_osifont(self, texte, taille):
    """Le monotrait mesure comme l'osifont : la mise en page deborde a
    l'impression sans que rien ne l'ait dit."""
    return _VRAIS_PREP["largeur_osifont"](prep.Osifont(), texte, taille)


CAS = [
    ("textes laisses tels quels (svg2hpgl les ignore)",
     "test_texte_vectorise",
     lambda: setattr(prep, "vectoriser_textes", textes_laisses_tels_quels),
     lambda: setattr(prep, "vectoriser_textes",
                     _VRAIS_PREP["vectoriser_textes"])),

    ("formes simples laissees telles quelles",
     "test_formes_simples_converties",
     lambda: setattr(prep, "convertir_formes", formes_laissees_telles_quelles),
     lambda: setattr(prep, "convertir_formes",
                     _VRAIS_PREP["convertir_formes"])),

    ("forme invisible convertie quand meme",
     "test_forme_invisible_ne_trace_rien",
     lambda: setattr(prep, "_ne_peint_rien", tout_est_peint),
     lambda: setattr(prep, "_ne_peint_rien", _VRAIS_PREP["_ne_peint_rien"])),

    ("ancre middle/end ignoree",
     "test_ancres_respectees",
     lambda: setattr(prep.Osifont, "largeur", largeur_sans_ancrage),
     lambda: setattr(prep.Osifont, "largeur",
                     _VRAIS_PREP["largeur_osifont"])),

    ("doublons caches conserves (la plume repasse)",
     "test_cache_confondu_retire_mais_pas_l_autre",
     lambda: setattr(prep, "retirer_caches_confondus", doublons_caches_conserves),
     lambda: setattr(prep, "retirer_caches_confondus",
                     _VRAIS_PREP["retirer_caches_confondus"])),

    ("pointille laisse en style, jamais decoupe",
     "test_pointille_devient_de_vrais_segments",
     lambda: setattr(prep, "pointiller_traits", pointille_laisse_en_style),
     lambda: setattr(prep, "pointiller_traits",
                     _VRAIS_PREP["pointiller_traits"])),

    ("commentaires XML conserves",
     "test_commentaires_retires",
     lambda: setattr(prep, "nettoyer", nettoyage_qui_garde_les_commentaires),
     lambda: setattr(prep, "nettoyer", _VRAIS_PREP["nettoyer"])),

    ("monotrait mesure a la chasse de l'osifont",
     "test_monotrait_plus_large_que_osifont",
     lambda: setattr(prep.Hershey, "largeur",
                     hershey_a_la_chasse_de_l_osifont),
     lambda: setattr(prep.Hershey, "largeur",
                     _VRAIS_PREP["largeur_hershey"])),


    ("coordonnées décimales",
     "test_coordonnees_entieres",
     lambda: setattr(noyau, "en_unites", sans_arrondi),
     lambda: setattr(noyau, "en_unites", _VRAIS["en_unites"])),

    ("une seule croix de raccord",
     "test_reperes_coincident",
     lambda: setattr(mosaique, "reperes", une_seule_croix),
     lambda: setattr(mosaique, "reperes", _VRAIS["reperes"])),

    ("croix calées sur la tuile, pas sur le dessin",
     "test_reperes_dans_le_dessin",
     lambda: setattr(mosaique, "reperes", croix_sur_la_tuile),
     lambda: setattr(mosaique, "reperes", _VRAIS["reperes"])),

    ("repassage à l'endroit, avec retour au départ",
     "test_passages_sans_deplacement",
     lambda: setattr(noyau, "en_hpgl", passages_a_l_endroit),
     lambda: setattr(noyau, "en_hpgl", _VRAIS["en_hpgl"])),

    ("IN; émis malgré le mode repérage",
     "test_reperage_sans_reinitialisation",
     reperage_qui_reinitialise_quand_meme,
     lambda: setattr(noyau, "en_hpgl", _VRAIS["en_hpgl"])),

    ("réglages ARMS lus mais jamais confrontés au gabarit",
     "test_arms_voit_un_type_de_repere_qui_ne_correspond_pas",
     arms_qui_ne_compare_pas_les_types,
     lambda: setattr(arms, "desaccords", _VRAIS["desaccords"])),

    ("A4 écrit dans l'ordre du papier, pas des axes machine",
     "test_l_a4_est_dans_les_axes_de_la_machine",
     a4_dans_l_ordre_du_papier,
     lambda: setattr(arms, "A4", _VRAIS["A4"])),

    ("page du gabarit officiel arrondie à l'A4",
     "test_gabarit_officiel_garde_ses_cotes_relevees",
     gabarit_officiel_arrondi_a_l_a4,
     lambda: setattr(arms, "PAGE", _VRAIS["PAGE"])),

    ("zone vérifiée sans la position du premier repère",
     "test_un_repere_hors_datteinte_est_signale_avant_impression",
     zone_verifiee_sans_le_premier_repere,
     lambda: setattr(arms, "tient_dans_la_zone", _VRAIS["tient_dans_la_zone"])),

    ("TB57 figé, donc impossible à éprouver",
     "test_sequence_de_scan_est_calculee",
     tb57_fige_dans_la_sequence,
     lambda: setattr(arms, "sequence_scan", _VRAIS["sequence_scan"])),

    ("repère reconnu à sa seule boîte englobante",
     "test_un_repere_ne_se_confond_pas_avec_un_carre",
     repere_reconnu_a_sa_seule_boite,
     lambda: setattr(roles, "reperes_arms", _VRAIS["reperes_arms"])),

    ("tolérance de couleur ramenée à l'exactitude",
     "test_la_couleur_decide_du_role",
     rouge_qui_cesse_d_etre_du_rouge,
     lambda: setattr(roles, "TOLERANCE_COULEUR", _VRAIS["TOLERANCE_COULEUR"])),

    ("contour ramené à une boîte englobante",
     "test_contour_entoure_le_dessin_sans_le_toucher",
     contour_reduit_a_sa_boite_englobante,
     lambda: setattr(contour, "contour", _VRAIS["contour"])),

    ("tolérance de contour décrochée du pas machine",
     "test_unites_accordees",
     tolerance_de_contour_trop_grossiere,
     lambda: setattr(contour, "TOLERANCE", _VRAIS["TOLERANCE"])),

    ("marge comptée d'un seul côté de la feuille",
     "test_feuille_imprimee_et_decoupe_se_recouvrent",
     feuille_dont_la_marge_ne_vaut_que_d_un_cote,
     lambda: setattr(arms, "composer", _VRAIS["composer"])),

    ("purge muette qui jette l'annonce du scan",
     "test_annonce_poussee_nest_jamais_avalee",
     purge_muette_qui_jette_les_annonces,
     lambda: setattr(arms.Ecoute, "recolter", _VRAIS["recolter"])),

    ("lignes d'un vidage prises pour des annonces",
     "test_vidage_de_configuration_nest_pas_pris_pour_des_annonces",
     annonces_decoupees_sur_les_CR_sans_voir_l_ETX,
     lambda: setattr(arms.Ecoute, "recolter", _VRAIS["recolter"])),

    ("unités par mm recopiées et laissées vieillir",
     "test_unites_accordees",
     unites_desaccordees,
     lambda: setattr(arms, "UNITES_PAR_MM", _VRAIS["UNITES_PAR_MM"])),

    ("rainage « corrigé » en découpe",
     "test_rainage_reste_du_rainage",
     rainage_devenu_coupe,
     lambda: materiaux.MATERIAUX.update(_VRAIS["MATERIAUX"])),

    ("taille d'un projet rétablie à l'affichage mais pas au dessin",
     "test_un_projet_rouvert_garde_la_TAILLE_du_dessin",
     echelles_non_accordees,
     lambda: setattr(__import__("pupitre").Pupitre,
                     "_accorder_echelles", _vraies["accorder"])),

    ("molette protégée seulement sur les widgets du constructeur",
     "test_la_molette_epargne_aussi_les_listes_nees_plus_tard",
     molette_non_protegee,
     lambda: setattr(__import__("pupitre").Pupitre,
                     "_proteger_de_la_molette", _vraies["molette"])),

    ("image de l'aperçu tournée dans l'ordre du pipeline",
     "test_limage_se_pose_sous_les_traces_au_bon_endroit",
     visuel_transforme_dans_l_ordre_du_pipeline,
     lambda: setattr(__import__("pupitre").Apercu,
                     "_peindre_visuel", _vraies["visuel"])),

    ("reconnaissance des repères figée à 20 mm",
     "test_des_reperes_rallonges_restent_des_reperes",
     reconnaissance_de_repere_figee_a_20,
     lambda: setattr(roles, "reperes_arms", _vraies["reperes"])),

    ("désaccord de taille dit pareil dans les deux sens",
     "test_une_branche_plus_longue_que_MARK_SIZE_nest_pas_une_faute",
     desaccord_de_taille_symetrique,
     lambda: setattr(arms, "desaccords", _vraies["desaccords"])),

    ("aperçu d'impression rendu par le moteur SVG de Qt",
     "test_lapercu_avant_impression_montre_le_motif",
     apercu_impression_par_qsvgrenderer,
     lambda: setattr(__import__("pupitre")._PageRendue, "_rendre",
                     staticmethod(_vraies["rendre"]))),

    ("TB51 annonçant une taille hors de la plage machine",
     "test_TB51_reste_dans_la_plage_de_la_machine",
     tb51_non_bride,
     lambda: setattr(arms, "BRANCHE_MAX_DECLAREE", _vraies["branche_max"])),

    ("vitesse de détection jamais lue du vidage",
     "test_la_vitesse_de_detection_est_lue_et_signalee",
     vitesse_de_detection_ignoree,
     lambda: setattr(arms, "UTILES", _vraies["utiles"])),

    ("profil dont la force sort des bornes machine",
     "test_profils_coherents",
     lambda: materiaux.MATERIAUX.__setitem__(
         "papier fictif", dict(vitesse=20, force=99, passages=1)),
     lambda: materiaux.MATERIAUX.pop("papier fictif", None)),
]


# --- ce qui n'était PAS éprouvé (03/09/2026) ----------------------------
# Vingt tests d'interface sur vingt-cinq et quatorze de test_traceur
# n'avaient pas de cas ici, contrairement à la règle 5 du dépôt. Et
# `test_bornes_de_condition` passait avec `BORNES = {}` : il prenait sa
# référence dans la table qu'il surveillait.

import conditions                                            # noqa: E402
import silhouette                                            # noqa: E402
import projet                                                # noqa: E402
import svg2hpgl                                              # noqa: E402

_vrais_2 = {}


def _pupitre():
    return __import__("pupitre")


def bornes_videes():
    """La faute : plus aucune borne, la machine écrête en silence."""
    _vrais_2["BORNES"] = dict(conditions.BORNES)
    conditions.BORNES.clear()


def regler_outil_qui_devine():
    """La faute d'origine, revenue par le silence : offset 0 si la
    relecture ne rend rien, et la valeur relue prise sans borne."""
    _vrais_2["regler_outil"] = conditions.regler_outil

    def deviner(fd, code, condition=1, offset=None, patience=30):
        if offset is None:
            actuel = conditions.lire(fd, conditions.OUTIL, condition)
            offset = actuel[1] if len(actuel) > 1 else 0
        conditions._ecrire(
            fd, f"\x1b.v:TC1002,{conditions.OUTIL},{condition},{code},{offset}\x03")
        return [conditions._etat(fd)]
    conditions.regler_outil = deviner


def hors_zone_sans_le_bas_gauche():
    """La faute d'avant le 03/09/2026 : seuls x1/y1 comptaient."""
    P = _pupitre().Pupitre
    _vrais_2["hors_zone"] = P._hors_zone
    P._hors_zone = lambda self, c: c[2] > self.media[0] or c[3] > self.media[1]


def origine_plancher_a_zero():
    """La faute : le champ refuse le négatif, on ne peut plus glisser."""
    fenetre().spn_x.setMinimum(0.0)


def bouton_grise_quand_ca_deborde():
    """La faute : le bouton se grise, sans recours."""
    P = _pupitre().Pupitre
    _vrais_2["recalculer"] = P._recalculer

    def grise(self):
        _vrais_2["recalculer"](self)
        self.b_envoyer.setEnabled(bool(self.brut) and not self.deborde)
    P._recalculer = grise


def ajuster_media_moins_deux_origines():
    """La faute exécutée le 03/09/2026 : « média − 2 × origine » offre de
    la place à une origine négative."""
    P = _pupitre().Pupitre
    _vrais_2["ajuster"] = P._ajuster

    def ancien(self):
        if not self.brut:
            return
        self.spn_ech.setValue(100.0)
        self._recalculer()
        x0, y0, x1, y1 = svg2hpgl.cadre(self.calcule)
        dispo_x = self.spn_mx.value() - 2 * self.spn_x.value()
        dispo_y = self.spn_my.value() - 2 * self.spn_y.value()
        f = min(1.0, dispo_x / max(x1 - x0, 1e-6),
                dispo_y / max(y1 - y0, 1e-6)) * 0.995
        self.spn_ech.setValue(f * 100.0)
    P._ajuster = ancien


def envoi_sans_ecretage():
    """La faute : les coordonnées hors zone partent telles quelles."""
    _vrais_2["decouper"] = mosaique.decouper
    mosaique.decouper = lambda polylignes, rect: polylignes


def envoi_sans_demander_OH():
    """La faute : aucun garde-fou READY sur le chemin du pupitre."""
    P = _pupitre().Pupitre
    _vrais_2["ecoute"] = P._machine_ecoute
    P._machine_ecoute = lambda self, fd: True


def machine_ecrite_meme_muette():
    """La faute exécutée le 03/09/2026 : tout widget est écrit, lu ou non."""
    from PySide6.QtWidgets import QComboBox
    P = _pupitre().Pupitre
    _vrais_2["a_ecrire"] = P._a_ecrire

    def tout(self):
        echelles = {p: e for p, _l, _pl, e, _s, _b in self.CHAMPS_MACHINE}
        lus = getattr(self, "machine_lue", {})
        voulu = {p: (w.currentData() if isinstance(w, QComboBox)
                     else w.value() * echelles.get(p, 1))
                 for p, w in self.widgets_machine.items()}
        return {p: v for p, v in voulu.items() if lus.get(p) != v}
    P._a_ecrire = tout


def offset_herite_dune_autre_condition():
    """La faute : l'offset n'est posé que s'il est lu, sinon il reste."""
    P = _pupitre().Pupitre
    _vrais_2["offset_lu"] = P.__dict__["_offset_lu"]
    P._offset_lu = lambda self, etat: (etat["offset"]
                                       if etat.get("offset") is not None
                                       else self.spn_offset.value())


def image_lue_comme_du_texte():
    """La faute d'origine, en version silencieuse : tout fichier est lu
    en texte, une image devient une chaîne de remplacement."""
    P = _pupitre().Pupitre
    _vrais_2["garder"] = P._garder_la_source

    def en_texte(self, chemin):
        self.image_source = None
        self.svg_source = open(chemin, encoding="utf-8",
                               errors="replace").read()
    P._garder_la_source = en_texte


def deux_widgets_dans_la_meme_case():
    """LA faute du 11/08/2026 : un widget rangé sur la case de « outil »."""
    from PySide6.QtWidgets import QLabel
    f = fenetre()
    grille = f.cmb_outil.parentWidget().layout()
    intrus = QLabel("intrus")
    grille.addWidget(intrus, 3, 1)
    _vrais_2["intrus"] = (grille, intrus)


def retirer_l_intrus():
    grille, intrus = _vrais_2.pop("intrus")
    grille.removeWidget(intrus)
    intrus.setParent(None)
    intrus.deleteLater()


def champ_jamais_place():
    from PySide6.QtWidgets import QSpinBox
    fenetre().spn_fantome = QSpinBox()


def retirer_le_fantome():
    f = fenetre()
    f.spn_fantome.deleteLater()
    del f.spn_fantome


def titre_avec_esperluette():
    from PySide6.QtWidgets import QGroupBox
    g = fenetre().findChildren(QGroupBox)[0]
    _vrais_2["titre"] = (g, g.title())
    g.setTitle("Print & cut")


def reglage_oublie_de_la_table():
    _vrais_2["reglage"] = projet.REGLAGES.pop()


def projet_qui_perd_un_reglage():
    """La faute : un réglage oublié à la relecture reprend son défaut."""
    _vrais_2["charger"] = projet.charger

    def sans_x(chemin):
        lu = _vrais_2["charger"](chemin)
        lu["reglages"].pop("spn_x", None)
        return lu
    projet.charger = sans_x


def empreinte_constante():
    """La faute : une empreinte qui ne dépend de rien ne dénonce rien."""
    _vrais_2["empreinte"] = projet.empreinte
    projet.empreinte = lambda reglages: "fixe"


def recalcul_qui_efface_la_source():
    P = _pupitre().Pupitre
    _vrais_2["recalculer"] = P._recalculer

    def efface(self):
        self.svg_source = None
        self.empreinte_export = None
        _vrais_2["recalculer"](self)
    P._recalculer = efface


def envoi_permis_sans_trace():
    P = _pupitre().Pupitre
    _vrais_2["recalculer"] = P._recalculer

    def permissif(self):
        _vrais_2["recalculer"](self)
        self.b_envoyer.setEnabled(True)
    P._recalculer = permissif


def barre_horizontale_interdite():
    from PySide6.QtCore import Qt
    fenetre().onglets.widget(0).setHorizontalScrollBarPolicy(
        Qt.ScrollBarAlwaysOff)


def barre_horizontale_au_besoin():
    from PySide6.QtCore import Qt
    fenetre().onglets.widget(0).setHorizontalScrollBarPolicy(
        Qt.ScrollBarAsNeeded)


def perforation_qui_ne_perfore_pas():
    _vrais_2["perforer"] = noyau.perforer
    noyau.perforer = lambda polylignes, coupe, saut: polylignes


def molette_qui_vole():
    """La faute d'avant le 14/08/2026 : aucun filtre sur les champs.

    (Remplacer `eventFilter` sur la classe ne suffit pas : PySide a déjà
    résolu la méthode virtuelle. On retire le filtre des widgets, comme
    avant la correction.)
    """
    from PySide6.QtWidgets import QSpinBox, QDoubleSpinBox, QComboBox
    f = fenetre()
    for classe in (QSpinBox, QDoubleSpinBox, QComboBox):
        for w in f.findChildren(classe):
            w.removeEventFilter(f._molette)


def colonne_figee():
    P = _pupitre().Pupitre
    _vrais_2["largeurs"] = P._ajuster_largeurs
    P._ajuster_largeurs = lambda self: self.colonne.setFixedWidth(360)


def colonne_libre():
    P = _pupitre().Pupitre
    P._ajuster_largeurs = _vrais_2["largeurs"]
    c = fenetre().colonne
    c.setMinimumWidth(0)
    c.setMaximumWidth(16777215)
    fenetre()._ajuster_largeurs()


def contour_dans_le_placement():
    projet.PLACEMENT.append("chk_contour")


def export_scelle_avant_de_poser():
    P = _pupitre().Pupitre
    _vrais_2["caler"] = P._caler_sur_la_feuille

    def avant(self, infos):
        self.empreinte_export = projet.empreinte(self._lire_reglages())
        ox, oy = infos["origine_dessin"]
        self.spn_x.setValue(ox)
        self.spn_y.setValue(oy)
        self.chk_arms.setChecked(True)
    P._caler_sur_la_feuille = avant


def apercu_sans_roles():
    A = _pupitre().Apercu
    _vrais_2["poser"] = A.poser

    def sans(self, polylignes, media, deborde, tuiles=(), roles=None, **k):
        _vrais_2["poser"](self, polylignes, media, deborde, tuiles, None, **k)
    A.poser = sans


def image_qui_ne_donne_rien():
    P = _pupitre().Pupitre
    _vrais_2["ouvrir_image"] = P._ouvrir_image
    P._ouvrir_image = lambda self, chemin: ([], [], [])


def cote_saisie_ignoree():
    P = _pupitre().Pupitre
    _vrais_2["cote"] = P._cote_saisie
    P._cote_saisie = lambda self, quoi, valeur: None


def souris_qui_ne_deplace_rien():
    fenetre().apercu.deplacer = None


def souris_rebranchee():
    fenetre().apercu.deplacer = fenetre()._traine


def projet_sans_image():
    _vrais_2["enregistrer"] = projet.enregistrer

    def sans(chemin, reglages, **k):
        k.pop("image", None)
        return _vrais_2["enregistrer"](chemin, reglages, **k)
    projet.enregistrer = sans


def onglet_qui_ne_sajuste_pas():
    fenetre().onglets.widget(0).setWidgetResizable(False)


def onglet_qui_sajuste():
    fenetre().onglets.widget(0).setWidgetResizable(True)


def onglet_renomme():
    fenetre().onglets.setTabText(1, "Outils")


def onglet_renomme_retabli():
    fenetre().onglets.setTabText(1, "Outil")


def hpgl_avec_VS():
    """La faute : émettre VS, que cette machine ignore."""
    vrai = _VRAIS["en_hpgl"]

    def avec_vs(*a, **k):
        prog, n = vrai(*a, **k)
        return prog.replace("SP", "VS10;\nSP", 1), n
    noyau.en_hpgl = avec_vs


def passages_ignores():
    vrai = _VRAIS["en_hpgl"]
    noyau.en_hpgl = (lambda polylignes, outil=1, force=None, passages=1,
                     reperage=False: vrai(polylignes, outil, force, 1, reperage))


def panneau_de_droite_perdu():
    _vrais_2["decouper"] = mosaique.decouper
    mosaique.decouper = (lambda polylignes, rect:
                         [] if rect[0] > 0 else _vrais_2["decouper"](polylignes, rect))


def type_2_dimensionne_comme_le_type_1():
    vrai = _VRAIS["composer"]

    def large(polylignes, **k):
        svg, infos = vrai(polylignes, **k)
        infos["page"] = (infos["page"][0] + 40.0, infos["page"][1] + 40.0)
        return svg, infos
    arms.composer = large


def type_1_traite_comme_le_2():
    vrai = _VRAIS["composer"]

    def toujours_2(polylignes, **k):
        k["type_repere"] = 2
        return vrai(polylignes, **k)
    arms.composer = toujours_2


def reperes_jamais_reconnus():
    roles.reperes_arms = lambda polylignes, **k: set()


def page_sur_mesure():
    vrai = _VRAIS["composer"]

    def mesure(polylignes, **k):
        k["page"] = None
        return vrai(polylignes, **k)
    arms.composer = mesure


def quatre_marges_ignorees():
    vrai = _VRAIS["composer"]

    def egales(polylignes, **k):
        k.pop("marges", None)
        return vrai(polylignes, **k)
    arms.composer = egales


def scan_sans_depart():
    _vrais_2["scanner"] = arms.scanner

    def fige(ecart_x, ecart_y, **k):
        return [], []
    arms.scanner = fige


def perforer_nest_plus_un_role():
    _vrais_2["ROLES"] = list(roles.ROLES)
    roles.ROLES[:] = [r for r in roles.ROLES if r != "perforer"]


def trous_non_bouches():
    _vrais_2["boucher"] = silhouette._boucher_les_trous
    silhouette._boucher_les_trous = lambda encre: encre


def suivi_qui_ne_se_referme_pas():
    _vrais_2["suivre"] = silhouette._suivre_le_bord
    silhouette._suivre_le_bord = lambda plein: [(0, 0)] * 400000


def lissage_sans_effet():
    _vrais_2["adoucir"] = silhouette.adoucir
    silhouette.adoucir = lambda points, passes=1: points


def simplification_sans_effet():
    _vrais_2["simplifier"] = silhouette._simplifier
    silhouette._simplifier = lambda points, tolerance: points


CAS += [
    ("bornes vidées : rien n'est refusé",
     "test_bornes_de_condition",
     bornes_videes,
     lambda: conditions.BORNES.update(_vrais_2["BORNES"])),

    ("regler_outil devine l'offset quand la relecture se tait ou se décale",
     "test_regler_outil_ne_devine_pas_loffset",
     regler_outil_qui_devine,
     lambda: setattr(conditions, "regler_outil", _vrais_2["regler_outil"])),

    ("débordement aveugle au bas-gauche",
     "test_une_origine_negative_deborde_mais_senvoie",
     hors_zone_sans_le_bas_gauche,
     lambda: setattr(_pupitre().Pupitre, "_hors_zone", _vrais_2["hors_zone"])),

    ("origine plafonnée à zéro",
     "test_une_origine_negative_deborde_mais_senvoie",
     origine_plancher_a_zero,
     lambda: fenetre().spn_x.setMinimum(-700.0)),

    ("bouton d'envoi grisé quand ça déborde",
     "test_une_origine_negative_deborde_mais_senvoie",
     bouton_grise_quand_ca_deborde,
     lambda: setattr(_pupitre().Pupitre, "_recalculer", _vrais_2["recalculer"])),

    ("« ajuster » compte média − 2 × origine, origine négative comprise",
     "test_ajuster_au_media_fait_tenir_depuis_une_origine_negative",
     ajuster_media_moins_deux_origines,
     lambda: setattr(_pupitre().Pupitre, "_ajuster", _vrais_2["ajuster"])),

    ("coordonnées hors zone envoyées telles quelles",
     "test_ce_qui_deborde_est_ecrete_avant_lenvoi",
     envoi_sans_ecretage,
     lambda: setattr(mosaique, "decouper", _vrais_2["decouper"])),

    ("envoi sans demander OH;",
     "test_lenvoi_demande_dabord_si_la_machine_ecoute",
     envoi_sans_demander_OH,
     lambda: setattr(_pupitre().Pupitre, "_machine_ecoute", _vrais_2["ecoute"])),

    ("réglages machine écrits sans avoir été lus",
     "test_les_reglages_machine_muets_ne_sont_pas_ecrits",
     machine_ecrite_meme_muette,
     lambda: setattr(_pupitre().Pupitre, "_a_ecrire", _vrais_2["a_ecrire"])),

    ("offset hérité d'une autre condition pour une plume",
     "test_une_plume_remet_loffset_a_zero",
     offset_herite_dune_autre_condition,
     lambda: setattr(_pupitre().Pupitre, "_offset_lu", _vrais_2["offset_lu"])),

    ("image lue comme du texte",
     "test_garder_la_source_ne_lit_pas_une_image_comme_du_texte",
     image_lue_comme_du_texte,
     lambda: setattr(_pupitre().Pupitre, "_garder_la_source", _vrais_2["garder"])),

    ("deux widgets dans la même case (la liste « outil » disparaît)",
     "test_aucune_case_occupee_deux_fois",
     deux_widgets_dans_la_meme_case,
     retirer_l_intrus),

    ("champ créé mais jamais rangé",
     "test_tous_les_champs_sont_places",
     champ_jamais_place,
     retirer_le_fantome),

    ("esperluette non doublée dans un titre",
     "test_aucun_titre_ne_perd_son_esperluette",
     titre_avec_esperluette,
     lambda: _vrais_2["titre"][0].setTitle(_vrais_2["titre"][1])),

    ("réglage absent de la table du projet",
     "test_tous_les_reglages_sont_enregistres",
     reglage_oublie_de_la_table,
     lambda: projet.REGLAGES.append(_vrais_2["reglage"])),

    ("projet rouvert qui oublie un réglage",
     "test_un_projet_revient_comme_il_est_parti",
     projet_qui_perd_un_reglage,
     lambda: setattr(projet, "charger", _vrais_2["charger"])),

    ("empreinte de placement constante",
     "test_un_deplacement_apres_export_est_signale",
     empreinte_constante,
     lambda: setattr(projet, "empreinte", _vrais_2["empreinte"])),

    ("recalcul qui efface le dessin gardé et l'empreinte",
     "test_un_recalcul_nefface_pas_ce_qui_a_ete_scelle",
     recalcul_qui_efface_la_source,
     lambda: setattr(_pupitre().Pupitre, "_recalculer", _vrais_2["recalculer"])),

    ("envoi permis sans aucun tracé",
     "test_un_role_sans_trace_ne_fait_pas_tomber_la_fenetre",
     envoi_permis_sans_trace,
     lambda: setattr(_pupitre().Pupitre, "_recalculer", _vrais_2["recalculer"])),

    ("barre horizontale interdite : le contenu se rogne en silence",
     "test_rien_nest_rogne_en_silence",
     barre_horizontale_interdite,
     barre_horizontale_au_besoin),

    ("pointillé du contour qui ne hache rien",
     "test_le_contour_se_coupe_en_pointille",
     perforation_qui_ne_perfore_pas,
     lambda: setattr(noyau, "perforer", _vrais_2["perforer"])),

    ("molette qui change les champs au passage",
     "test_la_molette_ne_change_pas_les_valeurs",
     molette_qui_vole,
     lambda: fenetre()._proteger_de_la_molette()),

    ("colonne à largeur figée",
     "test_la_colonne_na_pas_de_largeur_figee",
     colonne_figee,
     colonne_libre),

    ("le contour compte dans le placement : l'alerte crie pour rien",
     "test_le_contour_ne_declenche_pas_lalerte_de_deplacement",
     contour_dans_le_placement,
     lambda: projet.PLACEMENT.remove("chk_contour")),

    ("export scellé AVANT de poser le placement",
     "test_un_export_ne_se_denonce_pas_lui_meme",
     export_scelle_avant_de_poser,
     lambda: setattr(_pupitre().Pupitre, "_caler_sur_la_feuille",
                     _vrais_2["caler"])),

    ("aperçu qui perd les rôles",
     "test_lapercu_sait_le_role_de_chaque_trace",
     apercu_sans_roles,
     lambda: setattr(_pupitre().Apercu, "poser", _vrais_2["poser"])),

    ("image ouverte qui ne donne aucune géométrie",
     "test_ouvrir_une_image_ne_meurt_pas_en_silence",
     image_qui_ne_donne_rien,
     lambda: setattr(_pupitre().Pupitre, "_ouvrir_image",
                     _vrais_2["ouvrir_image"])),

    ("cote en millimètres sans effet sur l'échelle",
     "test_les_cotes_en_millimetres_pilotent_lechelle",
     cote_saisie_ignoree,
     lambda: setattr(_pupitre().Pupitre, "_cote_saisie", _vrais_2["cote"])),

    ("souris débranchée des champs de placement",
     "test_traîner_le_dessin_ecrit_dans_les_champs",
     souris_qui_ne_deplace_rien,
     souris_rebranchee),

    ("projet qui n'enregistre pas l'image",
     "test_un_projet_garde_une_image",
     projet_sans_image,
     lambda: setattr(projet, "enregistrer", _vrais_2["enregistrer"])),

    ("onglet qui ne s'ajuste pas en largeur",
     "test_les_onglets_defilent",
     onglet_qui_ne_sajuste_pas,
     onglet_qui_sajuste),

    ("onglet renommé",
     "test_les_onglets_sont_nommes",
     onglet_renomme,
     onglet_renomme_retabli),

    ("VS émis, que la machine ignore",
     "test_grammaire_hpgl",
     hpgl_avec_VS,
     lambda: setattr(noyau, "en_hpgl", _VRAIS["en_hpgl"])),

    ("passages ignorés",
     "test_passages_repassent_le_meme_chemin",
     passages_ignores,
     lambda: setattr(noyau, "en_hpgl", _VRAIS["en_hpgl"])),

    ("panneau de droite perdu à la découpe",
     "test_mosaique_ne_perd_rien",
     panneau_de_droite_perdu,
     lambda: setattr(mosaique, "decouper", _vrais_2["decouper"])),

    ("repères de type 2 dimensionnés comme du type 1",
     "test_reperes_composes_sont_de_type_2",
     type_2_dimensionne_comme_le_type_1,
     lambda: setattr(arms, "composer", _VRAIS["composer"])),

    ("type 1 traité comme du type 2 : branches rognées",
     "test_type_1_laisse_la_place_a_ses_branches",
     type_1_traite_comme_le_2,
     lambda: setattr(arms, "composer", _VRAIS["composer"])),

    ("repères d'une feuille composée jamais reconnus",
     "test_les_reperes_dune_feuille_composee_sont_reconnus",
     reperes_jamais_reconnus,
     lambda: setattr(roles, "reperes_arms", _VRAIS["reperes_arms"])),

    ("page taillée sur mesure : l'imprimante centre à sa façon",
     "test_la_feuille_a_imprimer_a_toujours_le_meme_format",
     page_sur_mesure,
     lambda: setattr(arms, "composer", _VRAIS["composer"])),

    ("quatre marges ignorées",
     "test_quatre_marges_independantes",
     quatre_marges_ignorees,
     lambda: setattr(arms, "composer", _VRAIS["composer"])),

    ("scan qui ne sait pas amener la tête",
     "test_le_scan_peut_amener_la_tete_avant_de_chercher",
     scan_sans_depart,
     lambda: setattr(arms, "scanner", _vrais_2["scanner"])),

    ("« perforer » retiré des rôles",
     "test_le_pointille_est_un_role_comme_un_autre",
     perforer_nest_plus_un_role,
     lambda: roles.ROLES.__setitem__(slice(None), _vrais_2["ROLES"])),

    ("trous non bouchés : un second contour intérieur",
     "test_une_image_se_detoure_trous_bouches",
     trous_non_bouches,
     lambda: setattr(silhouette, "_boucher_les_trous", _vrais_2["boucher"])),

    ("suivi de bord qui ne se referme pas",
     "test_le_suivi_de_bord_se_referme_sur_une_forme_tordue",
     suivi_qui_ne_se_referme_pas,
     lambda: setattr(silhouette, "_suivre_le_bord", _vrais_2["suivre"])),

    ("lissage sans effet",
     "test_le_lissage_adoucit_sans_deplacer",
     lissage_sans_effet,
     lambda: setattr(silhouette, "adoucir", _vrais_2["adoucir"])),

    ("simplification sans effet",
     "test_le_detourage_simplifie_sans_deformer",
     simplification_sans_effet,
     lambda: setattr(silhouette, "_simplifier", _vrais_2["simplifier"])),
]


# ----------------------------------------------------------------------
# Le repérage relu sur le firmware, 02/12/2026
# ----------------------------------------------------------------------

_vrais_arms = {"TERMINAUX": arms.TERMINAUX,
               "cause_echec": arms.cause_echec,
               "conclure": arms.conclure,
               "REPONSES_HPGL": dict(arms.REPONSES_HPGL),
               "demander_cr": arms.Ecoute.demander_cr}


def etat_2_ignore():
    """La faute d'origine : l'attente ne s'arrête que sur 6 et 10."""
    arms.TERMINAUX = ("6", "10")


def premiere_ligne_du_journal_prise_pour_la_cause():
    """La faute : lire la première entrée, sans regarder son âge."""
    def naive(texte_journal, recente=arms.ENTREE_RECENTE):
        for ligne in texte_journal.splitlines():
            champs = ligne.split(None, 2)
            if len(champs) >= 2:
                return {"code": champs[1], "message": champs[-1], "age": 0,
                        "recente": True,
                        "explication": arms.CAUSES.get(champs[1], "?")}
        return None
    arms.cause_echec = naive


def journal_muet_compte_pour_zero():
    """La faute du 11/08/2026 : un journal vide vaut « aucune erreur »."""
    def sans_distinction(bilan, valeur, ecoute, depart=0.0,
                         lire_journal=None):
        bilan.etat, bilan.issue = valeur, arms.issue(valeur)
        bilan.cause = arms.cause_echec(lire_journal(fd=ecoute.fd))
        return bilan
    arms.conclure = sans_distinction


def trames_hpgl_anonymes():
    """La faute : ne plus savoir ce que sont `1,254` et sa sœur."""
    arms.REPONSES_HPGL.clear()


def OZ_lue_sans_vider_le_tampon():
    """La faute : prendre la première trame à CR venue pour la réponse."""
    def sans_recolte(self, question, depart=0.0, delai=2.0):
        arms.conditions._ecrire(self.fd, question)
        self._avaler()
        i = self.reste.find(b"\r")
        trame, self.reste = self.reste[:i], self.reste[i + 1:]
        return trame.decode("ascii", "replace").strip()
    arms.Ecoute.demander_cr = sans_recolte


CAS += [
    ("état 2 (repères trouvés) absent des états finaux",
     "test_une_detection_reussie_est_reconnue",
     etat_2_ignore,
     lambda: setattr(arms, "TERMINAUX", _vrais_arms["TERMINAUX"])),

    ("première ligne du journal prise pour la cause de l'échec",
     "test_la_cause_dun_echec_vient_du_journal",
     premiere_ligne_du_journal_prise_pour_la_cause,
     lambda: setattr(arms, "cause_echec", _vrais_arms["cause_echec"])),

    ("journal muet compté comme journal sans erreur",
     "test_un_journal_muet_nest_pas_un_journal_sans_erreur",
     journal_muet_compte_pour_zero,
     lambda: setattr(arms, "conclure", _vrais_arms["conclure"])),

    ("réponses HP-GL redevenues des trames anonymes",
     "test_une_reponse_hpgl_nest_pas_le_resultat_du_scan",
     trames_hpgl_anonymes,
     lambda: arms.REPONSES_HPGL.update(_vrais_arms["REPONSES_HPGL"])),

    ("OZ lue sans vider le tampon d'abord",
     "test_la_reponse_a_OZ_nest_pas_un_reste_du_tampon",
     OZ_lue_sans_vider_le_tampon,
     lambda: setattr(arms.Ecoute, "demander_cr",
                     _vrais_arms["demander_cr"])),
]


def main():
    print("Chaque ligne : on casse la propriété, le test doit s'en "
          "apercevoir.\n")
    aveugles = []
    for intitule, nom_test, casser, reparer in CAS:
        casser()
        try:
            if hasattr(T, nom_test):
                getattr(T, nom_test)()
            elif hasattr(PP, nom_test):
                getattr(PP, nom_test)()
            else:
                getattr(P, nom_test)(fenetre())
            vu = False
        except AssertionError:
            vu = True
        except Exception:
            vu = True
        finally:
            reparer()
        print(f"  {'vu   ' if vu else 'AVEUGLE'}  {intitule}")
        if not vu:
            aveugles.append((intitule, nom_test))

    print()
    if aveugles:
        for intitule, nom_test in aveugles:
            print(f"{nom_test} ne voit pas « {intitule} » : il ne surveille "
                  f"pas ce qu'il prétend.")
        return 1
    print(f"Les {len(CAS)} propriétés sont réellement surveillées.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
