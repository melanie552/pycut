# Scénario de test manuel de la gestion audio

Ce scénario couvre les fonctionnalités de la branche `feat/gestion-audio`. Les étapes sont à suivre dans l'ordre. Compter 30 minutes environ.

Chaque case à cocher décrit le résultat attendu. En cas d'échec, noter le numéro de l'étape et le message affiché dans le terminal s'il y en a un.

## 0. Préparation

Prévoir trois fichiers.

- V1, une vidéo avec du son, de plus de 10 s
- V2, une autre vidéo avec du son
- M1, un fichier son (mp3, wav, ogg, flac ou m4a)

Lancer l'application.

```bash
cd ~/Documents/iut/but3/semestre5/cours/R5.A.06/pycut
git checkout feat/gestion-audio
source ../R5A06/bin/activate
python main.py
```

Ouvrir un nouveau projet et importer V1, V2 et M1 dans l'onglet Médias.

- [ ] 0.1 M1 apparaît dans la liste avec l'icône des fichiers son.

## 1. Aperçu d'un fichier son

1. Double-cliquer sur M1 dans la liste des médias.
   - [ ] Le lecteur affiche une note de musique et le nom du fichier, et le son est joué.
   - [ ] Le vumètre à droite des commandes bouge pendant la lecture.
2. Baisser le curseur de volume d'écoute, puis cliquer sur le bouton muet à sa gauche.
   - [ ] Le son baisse puis se coupe. Recliquer pour le rétablir.
3. Laisser la lecture aller jusqu'à la fin du fichier.
   - [ ] La lecture s'arrête d'elle-même.
4. Cliquer sur le bouton « Latence 30 ms » à droite du volume d'écoute.
   - [ ] Un panneau « Compensation de latence » s'ouvre avec la valeur en millisecondes et un bouton Par défaut.
5. Mettre 200 ms, fermer puis relancer l'application.
   - [ ] Le bouton affiche toujours « Latence 200 ms ». Remettre ensuite la valeur par défaut.

## 2. Clips son dans la timeline

1. Glisser V1 sur la piste Vidéo 1 à 0 s.
2. Glisser M1 sur la piste Vidéo 2 à 2 s.
   - [ ] M1 n'est pas posé sur une piste vidéo mais sur la piste Audio 1.
   - [ ] Après une ou deux secondes, la forme d'onde de M1 se dessine dans le clip.
3. Placer la tête de lecture à 0 s et lancer la lecture.
   - [ ] On entend V1 et M1 en même temps à partir de 2 s.
   - [ ] L'image affichée reste celle de V1.
4. Pendant la lecture, passer la vitesse à 2x puis revenir à 1x.
   - [ ] Le son suit la vitesse sans devenir aigu.
5. Déplacer M1 pour qu'il dépasse la fin de V1, puis lire la fin du montage.
   - [ ] Après la fin de V1, l'écran est noir mais M1 continue de jouer.
   - [ ] La lecture s'arrête à la fin de M1.

## 3. Son du clip

1. Cliquer sur le clip V1.
   - [ ] Le panneau Options d'effet affiche en tête la carte « Son du clip » avec Volume et Balance.
2. Mettre le volume à -20 dB.
   - [ ] Le son de V1 baisse pendant la lecture (en moins d'une seconde).
3. Mettre la balance à -100.
   - [ ] Le son de V1 ne sort plus qu'à gauche. Remettre la balance à 0.
4. Placer la tête de lecture au début de V1, activer le chronomètre du Volume, avancer de 3 s et mettre le volume à 0 dB.
   - [ ] Deux losanges apparaissent sur le clip et le son monte progressivement entre les deux.
5. Cocher Muet dans la carte.
   - [ ] Le son de V1 est coupé et le clip affiche « [muet] ».
6. Sélectionner V1 dans la timeline et appuyer sur M.
   - [ ] Le son revient et la mention « [muet] » disparaît.
7. Mettre le volume à +40 dB.
   - [ ] Le curseur va jusqu'à +40 dB et le son sature fortement. Revenir à 0 dB.
8. Cliquer sur Normaliser.
   - [ ] Le volume change pour que la crête du son atteigne -1 dB.

## 4. Séparer le son d'une vidéo

1. Clic droit sur V1, menu Audio, « Séparer le son de la vidéo ».
   - [ ] Un clip son V1 apparaît sur une piste audio libre (une piste est ajoutée si besoin), avec sa forme d'onde.
   - [ ] Le clip vidéo affiche « [son séparé] ».
   - [ ] Le son est toujours entendu une seule fois pendant la lecture.
2. Déplacer le clip son de 1 s vers la droite et lire.
   - [ ] Le son est décalé par rapport à l'image.
3. Supprimer le clip son.
   - [ ] La vidéo est maintenant muette.
4. Annuler (Ctrl+Z) puis cliquer sur la vidéo et choisir « Rattacher le son » dans la carte Son du clip.
   - [ ] Le clip son disparaît et la vidéo retrouve son son.
5. Sélectionner V1 et appuyer sur Ctrl+L.
   - [ ] Le son est de nouveau séparé.
6. Couper la vidéo V1 (pas le son) à 3 s puis à 6 s, puis rattacher le son du morceau du milieu.
   - [ ] Le morceau du milieu retrouve son son.
   - [ ] Le clip son n'est plus présent qu'avant 3 s et après 6 s.
   - [ ] Pendant la lecture, le son est entendu une seule fois sur toute la durée.
7. Rattacher le son des deux autres morceaux.
   - [ ] Il ne reste plus de clip son de V1 sur la piste audio. Séparer de nouveau le son de V1 (Ctrl+L sur chaque morceau) pour la suite.

## 5. Pistes

1. Cliquer sur le bouton M de la piste qui contient M1.
   - [ ] Le bouton devient rouge, le clip est grisé et on ne l'entend plus.
2. Cliquer sur le bouton S d'une autre piste audio.
   - [ ] Seule cette piste est entendue. Désactiver ensuite M et S.
3. Clic droit sur l'en-tête d'une piste audio, puis « Volume de la piste ».
   - [ ] Après validation de -10 dB, la valeur s'affiche sous le nom de la piste et toute la piste est moins forte.
4. Annuler deux fois.
   - [ ] Le volume puis l'état de la piste reviennent en arrière.

## 6. Effets audio

1. Ouvrir l'onglet Effets.
   - [ ] On voit les catégories Audio (volume et dynamique, égaliseur et filtres, distorsion, espace et modulation, restauration et voix, stéréo).
2. Glisser Saturation sur le clip son de V1.
   - [ ] Le son devient saturé. La carte propose Drive, Type, Mélange et Sortie.
3. Changer le type en Fuzz puis en Lampe.
   - [ ] Le caractère de la distorsion change.
4. Ajouter Écho puis Réverbération au même clip.
   - [ ] Les cartes indiquent que leurs réglages sont fixes sur tout le clip.
   - [ ] On entend l'écho et la réverbération.
5. Ajouter Hauteur (pitch) et mettre +5 demi-tons.
   - [ ] La voix devient aiguë sans que la durée change.
6. Décocher la case de la carte Saturation.
   - [ ] La saturation n'est plus entendue.
7. Glisser un effet audio sur une zone vide de la timeline.
   - [ ] Rien n'est créé (un effet audio se pose sur un clip).
8. Dans les préréglages, appliquer « Son - Téléphone » au clip son.
   - [ ] Le son ressemble à un appel téléphonique.

## 7. Synchronisation de l'image et du son

1. Lire une vidéo où quelqu'un parle face caméra ou tape dans ses mains.
   - [ ] Le son et le mouvement des lèvres sont calés.
2. Si l'image est en avance sur le son (fréquent avec un casque Bluetooth), augmenter la latence par pas de 20 ms jusqu'à ce que ce soit calé.
   - [ ] L'image se recale sans que la lecture s'interrompe.

## 8. Transitions

Le fondu du son suit les transitions des clips qui portent leur son. Commencer par rattacher le son de V1 (carte Son du clip de la vidéo).

1. Mettre V2 juste après V1 sur la même piste vidéo, et poser un fondu enchaîné sur la coupe.
   - [ ] Pendant la transition, le son de V1 baisse pendant que celui de V2 monte, sans trou.
2. Poser une transition au début de V1.
   - [ ] Le son monte en même temps que l'image apparaît.

## 9. Export

1. Cliquer sur Exporter et choisir le type « Son seul WAV ».
   - [ ] Le fichier WAV contient le mixage complet (volumes, pistes muettes, effets, transitions).
2. Exporter de nouveau en « Son seul MP3 », puis en « Vidéo MP4 ».
   - [ ] Le son de la vidéo exportée est identique à celui entendu dans le lecteur.
3. Clic droit sur un clip son, menu Audio, « Exporter le son du clip ».
   - [ ] Le fichier ne contient que ce clip, avec ses effets.

## 10. Enregistrement du projet

1. Enregistrer le projet, revenir aux projets puis le rouvrir.
   - [ ] Volumes, images clés, sons séparés, effets audio et réglages des pistes sont conservés.
2. Ouvrir un projet créé avant cette branche.
   - [ ] Il s'ouvre normalement et ses clips ont un volume de 0 dB.
