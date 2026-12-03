# Scénario de test manuel des effets, transitions et de la timeline

Ce scénario couvre toutes les fonctionnalités de la branche `feature/gestion-effets`. Les étapes sont à suivre dans l'ordre car chaque partie s'appuie sur la précédente. Compter 30 à 40 minutes.

Chaque case à cocher décrit le résultat attendu. En cas d'échec, noter le numéro de l'étape et le message affiché dans le terminal s'il y en a un.

## 0. Préparation

Prévoir quatre fichiers.

- V1 et V2, deux vidéos de plus de 10 s, si possible avec du son
- V3, une vidéo courte d'environ 3 s
- IMG, une image png ou jpg

Lancer l'application.

```bash
cd ~/Documents/iut/but3/semestre5/cours/R5.A.06/pycut
git checkout feature/gestion-effets
source ../R5A06/bin/activate
python main.py
```

Ouvrir un nouveau projet et importer V1, V2, V3 et IMG dans l'onglet Médias.

- [ ] 0.1 La timeline s'affiche à partir de 00:00 (et non 00:50).
- [ ] 0.2 Les boutons Annuler et Rétablir sont grisés.

## 1. Bibliothèque d'effets

1. Ouvrir l'onglet Effets.
   - [ ] On voit les catégories Transitions, Préréglages, Couleur et lumière, Flou et netteté, Stylisation, Transformation et Fondus.
2. Cliquer sur « Vignettage ».
   - [ ] Sa description et la liste de ses paramètres s'affichent en bas du panneau.
3. Taper `flou` dans la recherche.
   - [ ] Seuls les effets de flou restent visibles (Flou gaussien, Flou directionnel, Fondu flou). Vider le champ ensuite.

## 2. Appliquer un effet sur un clip

1. Glisser V1 sur la piste Vidéo 1 à 0 s.
   - [ ] Le bouton Annuler devient actif.
2. Glisser Flou gaussien sur le clip V1.
   - [ ] Au survol, le clip est entouré de pointillés blancs.
   - [ ] Au lâcher, l'aperçu devient flou, le clip affiche `fx Flou gaussien` et le panneau Options d'effet montre la carte « Flou gaussien ».
3. Le clip étant sélectionné, double-cliquer sur Noir et blanc dans la bibliothèque.
   - [ ] L'effet s'ajoute au clip et l'aperçu passe en noir et blanc.
4. Glisser Vignettage directement dans le panneau Options d'effet.
   - [ ] L'effet s'ajoute au clip.
5. Cliquer sur le bouton « + Effet » puis choisir Stylisation, puis Pixelisation.
   - [ ] L'effet s'ajoute au clip.

## 3. Réglages et aperçu

1. En pause, bouger le curseur Rayon du flou.
   - [ ] L'aperçu change en direct.
2. Taper `50` dans la case du rayon et valider.
   - [ ] Le curseur suit la valeur.
3. Cliquer sur le bouton fx du lecteur.
   - [ ] L'image s'affiche sans effets.
4. Cliquer de nouveau sur fx.
   - [ ] Les effets reviennent.

## 4. Gérer la pile d'effets

1. Décocher la case d'activation de « Noir et blanc ».
   - [ ] La carte se grise, la couleur revient et le badge du clip indique l'effet comme contourné. Recocher ensuite.
2. Sur « Pixelisation », cliquer sur la flèche vers le haut jusqu'à la placer en premier.
   - [ ] Le rendu change, car l'ordre des effets compte.
3. Cliquer sur le bouton Dupliquer de « Vignettage ».
   - [ ] Une copie s'ajoute juste en dessous.
4. Cliquer sur le bouton Réinitialiser du flou.
   - [ ] Le rayon revient à 10.
5. Cliquer sur le triangle de repli d'une carte.
   - [ ] La carte se replie. Cliquer de nouveau pour la déplier.
6. Faire un clic droit sur une carte.
   - [ ] Le menu propose Contourner, Monter, Descendre, Dupliquer, Copier cet effet, Réinitialiser et Supprimer.
7. Supprimer « Pixelisation » avec la croix de la carte, puis le vignettage dupliqué avec le clic droit.
   - [ ] Seul l'effet visé disparaît à chaque fois.

## 5. Images clés

1. Ajouter Transformation et placer la tête de lecture à 1 s.
2. Cliquer sur le chronomètre de « Rotation ».
   - [ ] Il devient jaune et un losange apparaît en haut du clip.
3. Aller à 4 s et régler la rotation sur `90`.
   - [ ] Un deuxième losange apparaît.
4. Aller à 2,5 s.
   - [ ] La rotation affichée est d'environ 45°.
5. Cliquer sur le bouton image clé précédente, puis sur image clé suivante.
   - [ ] La tête de lecture saute sur chaque image clé.
6. À 2,5 s, cliquer sur le bouton losange.
   - [ ] Une image clé est ajoutée à cette position.
7. Cliquer de nouveau sur le losange au même endroit.
   - [ ] L'image clé est retirée.
8. Faire un clic droit sur le chronomètre, choisir « Interpolation constante » et aller à 3,9 s.
   - [ ] La rotation reste à 0°. Remettre ensuite « Interpolation linéaire ».
9. Lancer la lecture depuis 0 s.
   - [ ] L'image tourne progressivement entre 1 s et 4 s.
10. Décocher le chronomètre.
    - [ ] Les losanges disparaissent et la valeur courante est conservée.

## 6. Préréglages

1. Ajouter V2 sur Vidéo 1, collé juste après V1.
2. Sélectionner V2 et double-cliquer sur le préréglage Cinématique.
   - [ ] Cinq effets apparaissent, avec bandes noires, image plus chaude et vignettage.
3. Supprimer « Luminosité et contraste » avec la croix de sa carte.
   - [ ] La croix est visible et n'est pas cachée sous la barre de défilement.
4. Ouvrir le menu Préréglages du panneau, choisir « Enregistrer la pile comme préréglage » et le nommer `MonLook`.
   - [ ] MonLook apparaît dans la bibliothèque, marqué comme préréglage personnel.
5. Faire un clic droit sur MonLook puis « Supprimer ce préréglage ».
   - [ ] Il disparaît de la bibliothèque.
6. Essayer d'enregistrer un préréglage nommé `Vintage`.
   - [ ] Un message indique que ce nom est réservé.

## 7. Copier et coller des effets

1. Faire un clic droit sur V2, puis Effets et Copier les effets.
2. Faire un clic droit sur V1, puis Coller les effets.
   - [ ] Les effets s'ajoutent à la suite de ceux de V1.
3. Sélectionner V1 et faire Ctrl+Maj+C, puis sélectionner V2 et faire Ctrl+Maj+V.
   - [ ] Le copier-coller fonctionne aussi au clavier.
4. Faire un clic droit sur un clip, puis Contourner tous les effets.
   - [ ] Tous ses effets sont désactivés. Les réactiver ensuite.
5. Faire un clic droit sur une carte, choisir Copier cet effet, puis le coller sur un autre clip avec le bouton Coller du panneau.
   - [ ] Seul cet effet est collé.
6. Cliquer sur le bouton Supprimer tous les effets du panneau.
   - [ ] Une confirmation est demandée, puis tous les effets du clip sont supprimés.

## 8. Calques d'effets

1. Glisser Sépia dans une zone vide de la timeline.
   - [ ] Une piste orange « Effets 1 » se crée avec un calque « Sépia ».
   - [ ] Ce calque agit sur V1 comme sur V2 quand la tête de lecture est dessus.
2. Cliquer dans le vide pour tout désélectionner, puis double-cliquer sur Grain film.
   - [ ] Un nouveau calque est créé à la position de la tête de lecture.
3. Cliquer sur le bouton « + Piste Effets ».
   - [ ] Un calque vide est créé et sélectionné.
4. Étirer un calque par ses bords.
   - [ ] Il s'allonge et se raccourcit.
5. Essayer de déplacer un calque sur Vidéo 1.
   - [ ] Il revient sur sa piste.
6. Essayer de glisser V3 sur la piste Effets.
   - [ ] La vidéo atterrit sur la piste vidéo la plus proche.
7. Sélectionner un calque, placer la tête de lecture en son milieu et appuyer sur C.
   - [ ] Le calque est coupé en deux.
8. Supprimer les calques vides en trop avec la touche Suppr.

## 9. Coupe d'un clip animé

1. Placer la tête de lecture à 2,5 s sur V1, entre ses deux images clés de rotation, et appuyer sur C.
   - [ ] Le clip est coupé.
   - [ ] La moitié droite garde ses effets et son animation continue au même endroit.
2. Modifier un effet de la moitié droite.
   - [ ] La moitié gauche ne change pas.

## 10. Rognage et magnétisme

1. Tirer le bord droit de V3 vers la droite.
   - [ ] Il bloque à la durée réelle de la vidéo.
2. Tirer le bord gauche de V3 d'une seconde vers la droite et lire le clip.
   - [ ] Il commence plus loin dans la vidéo.
3. Déplacer V3 près de la fin de V2.
   - [ ] Il s'accroche au bord de V2. Il s'accroche aussi à la tête de lecture.
4. Appuyer sur S (timeline sélectionnée) ou cliquer sur le bouton aimant.
   - [ ] Le bouton se désactive et le déplacement devient libre. Réactiver ensuite le magnétisme.
5. Recoller V3 juste après V2.

## 11. Transitions

1. Glisser Fondu enchaîné sur la coupe entre V1 et V2.
   - [ ] Un bloc en dégradé apparaît, centré sur la coupe.
   - [ ] Le panneau de droite indique « Entre deux clips ».
2. Placer la tête de lecture au milieu du bloc.
   - [ ] L'aperçu mélange les deux vidéos à parts égales.
3. Étirer un bord du bloc.
   - [ ] La durée change des deux côtés et le champ Durée suit.
4. Dans le panneau, choisir le type Volet, la direction « Depuis le haut » et une douceur de 50 %.
   - [ ] L'aperçu suit chaque réglage.
5. Mettre la durée à `20`.
   - [ ] Elle est limitée à la durée du clip le plus court.
6. Mettre la progression sur « Lissée ».
7. Glisser Fondu à la couleur sur le début de V1.
   - [ ] Le panneau indique « Apparition depuis le noir » et l'image sort du noir.
8. Faire un clic droit sur V3, puis Transitions, À la fin du clip et Iris.
   - [ ] Le bloc se place à la fin de V3.
9. Placer la tête de lecture près de la coupe entre V2 et V3 et faire Ctrl+T (timeline sélectionnée).
   - [ ] Un fondu enchaîné se pose sur cette coupe.
10. Double-cliquer sur Glissement dans la bibliothèque, tête de lecture près d'une coupe.
    - [ ] La transition de cette coupe est remplacée par un glissement.
11. Double-cliquer sur une transition alors que la tête de lecture est loin de toute coupe.
    - [ ] Un message explicatif s'affiche.
12. Tester Poussée, Zoom croisé et Fondu flou en changeant le type d'une transition.
    - [ ] Chacune s'affiche correctement dans l'aperçu.
13. Poser IMG sur Vidéo 1, collée à une vidéo, et mettre une transition entre les deux.
    - [ ] Le mélange fonctionne aussi avec l'image.
14. Supprimer une transition avec la touche Suppr, une autre avec la croix du panneau et une troisième par clic droit.
    - [ ] Chacune disparaît.
15. Écarter V2 de V1 avec la souris.
    - [ ] La transition entre les deux disparaît.

## 12. Lecture complète

1. Faire Ctrl+Z pour recoller les clips, puis lancer la lecture depuis 0 s.
   - [ ] La lecture enchaîne sans blocage l'apparition depuis le noir, les effets (dont la rotation animée), les transitions, les calques et la fin en iris.
2. Poser IMG sur Vidéo 2, au-dessus de V1, et lui appliquer un effet comme Négatif.
   - [ ] L'image s'affiche avec son effet par-dessus la vidéo.
   - [ ] Le son de la vidéo continue pendant ce temps.

## 13. Annuler et rétablir

Pour chaque action ci-dessous, faire Ctrl+Z puis Ctrl+Y et vérifier le retour en arrière puis le rétablissement.

- [ ] 13.1 Déplacer un clip.
- [ ] 13.2 Couper un clip.
- [ ] 13.3 Rogner une vidéo.
- [ ] 13.4 Ajouter puis supprimer une piste.
- [ ] 13.5 Ajouter, supprimer et réordonner un effet.
- [ ] 13.6 Glisser un curseur d'effet dans un sens puis dans l'autre. Un seul Ctrl+Z annule tout le glissement.
- [ ] 13.7 Créer une image clé.
- [ ] 13.8 Ajouter une transition, l'étirer et changer son type.
- [ ] 13.9 Appliquer un préréglage. Un seul Ctrl+Z retire les cinq effets.
- [ ] 13.10 Après Ctrl+Z, le clip sélectionné le reste, et l'aperçu comme le panneau sont à jour.
- [ ] 13.11 Ctrl+Maj+Z et les boutons Annuler et Rétablir fonctionnent aussi, et sont grisés quand il n'y a rien à annuler ou à rétablir.
- [ ] 13.12 Cliquer dans une case de valeur, taper un chiffre puis faire Ctrl+Z. Seul le texte de la case est annulé, pas la timeline.

## 14. Sauvegarde et rechargement

1. Enregistrer le projet, retourner aux projets puis rouvrir le projet.
   - [ ] On retrouve tout, c'est-à-dire clips rognés, effets, images clés, calques, transitions et réglages.
   - [ ] Juste après l'ouverture, le bouton Annuler est grisé.

## 15. Compatibilité avec les anciens projets

1. Fermer l'application, faire `git checkout develop` puis `python main.py`.
2. Créer un projet avec une vidéo et l'ancien effet « Noir & blanc » posé sur la timeline, puis enregistrer.
3. Fermer l'application, revenir avec `git checkout feature/gestion-effets` et rouvrir ce projet.
   - [ ] Le projet se charge sans erreur.
   - [ ] L'effet est devenu un calque d'effets « Noir et blanc » réglable.

## 16. Export

1. Reprendre le projet de l'étape 14 et cliquer sur Exporter.
   - [ ] La progression s'affiche et l'export se termine.
2. Ouvrir le fichier MP4 obtenu.
   - [ ] Il correspond à l'aperçu, avec effets, animation, calques, transitions (dont l'apparition et la fin en iris) et image en surimpression.
   - [ ] Le son est présent.
3. Relancer un export et l'annuler.
   - [ ] L'annulation fonctionne.

## 17. Cas limites

- [ ] 17.1 Supprimer un clip qui porte une transition. La transition disparaît, et Ctrl+Z ramène les deux.
- [ ] 17.2 Supprimer la piste Vidéo 1 et confirmer. Les clips et leurs transitions disparaissent sans erreur.
- [ ] 17.3 Zoomer et dézoomer avec les boutons plus et moins. Les blocs de transition et les losanges restent bien placés.
- [ ] 17.4 Réduire la fenêtre. Les boutons des cartes d'effet restent visibles et les noms longs se terminent par « … ».
- [ ] 17.5 Pendant toute la session, aucune trace d'erreur (`Traceback`) n'apparaît dans le terminal.
