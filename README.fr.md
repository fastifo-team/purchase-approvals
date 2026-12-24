# Validation des achats

**Une demande d'achat trouve seule son chemin jusqu'aux personnes qui doivent l'accepter, et chacun voit chez qui elle se trouve.**

[English version](README.md). Une démonstration de [Fastifo](https://fastifo.com) : l'entreprise Orvane et ses salariés sont inventés.

![Le tableau : une colonne par personne, et dedans les demandes qui l'attendent](docs/fr.png)

## Ce que ça change

Valider les achats par e-mail fonctionne jusqu'au jour où un message se perd dans la pile, ou jusqu'aux premiers congés. Ici :

- **Les bonnes personnes, dans le bon ordre.** Le chef de service d'abord, la finance au-delà de 500 €, la direction au-delà de 5 000 € ou dès que le budget serait dépassé.
- **Une page dit chez qui.** Chaque demande est rangée sous le nom de la personne qu'elle attend, avec le nombre de jours passés là.
- **Les congés n'arrêtent rien.** Pendant une absence, c'est le remplaçant qui décide.
- **Le dernier accord établit le bon de commande** et lui donne le numéro suivant.
- **Tout est gardé :** qui a demandé, qui a décidé, quand et pourquoi. L'historique ne peut pas être réécrit.

## L'essayer

Il faut Python 3.10 ou plus récent, et rien d'autre. Sous Windows, écrivez `python` au lieu de `python3`.

```bash
git clone https://github.com/fastifo-team/purchase-approvals.git
cd purchase-approvals
python3 app.py --lang fr
```

Ouvrez ensuite http://127.0.0.1:8000. Vous êtes Driss Amrani, chef de l'atelier.

1. Ouvrez la demande 0012, la colle à bois, et acceptez-la : son bon de commande est établi.
2. Commencez une nouvelle demande et changez le prix : les personnes qui devront l'accepter s'affichent pendant que vous écrivez.
3. Changez de personne, en haut à droite, et regardez la même entreprise avec d'autres yeux.

![Une demande : ce qui est demandé, la décision à prendre et le chemin suivi](docs/detail-fr.png)

## Quand ça se passe mal

| Ce qui arrive | Ce que fait l'application |
|---|---|
| Deux personnes décident de la même demande à la même seconde | Une seule décision compte, et l'autre personne est prévenue |
| Quelqu'un devrait accepter sa propre demande | Son tour est sauté. S'il ne reste personne, la demande va à la direction |
| Le prix monte après un accord | Les accords repartent de zéro. S'il baisse, ils restent valables |
| La demande dépasse le budget | Elle monte jusqu'à la direction, quel que soit le montant |
| Personne ne bouge | Au-delà de deux jours ouvrés dans les mêmes mains, elle passe en rouge, et `python3 app.py remind` dit qui relancer |

## Dans votre entreprise

Les niveaux, les montants et les délais tiennent dans un seul fichier court, [rules.py](rules.py), écrit pour être lu par la personne qui les décide. Nous écririons le vôtre avec vous.

Trois choses manquent ici, parce qu'elles dépendent de ce que vous utilisez déjà : la connexion (dans cette démonstration, on choisit qui on est), l'envoi des relances par e-mail, et le passage des commandes dans votre comptabilité.

## À l'intérieur

Du Python, avec sa seule bibliothèque standard. Le code et ses commentaires sont en anglais.

| Fichier | Ce qu'il contient |
|---|---|
| [rules.py](rules.py) | Qui accepte quoi. Ni base de données, ni page web |
| [purchases.py](purchases.py) | Les demandes, les décisions, les budgets et l'historique, gardés dans SQLite |
| [app.py](app.py), [pages.py](pages.py), [texts.py](texts.py) | Les pages, en français et en anglais |
| [demo.py](demo.py) | L'entreprise inventée |
| [web.py](web.py), [i18n.py](i18n.py) | La petite base commune à nos démonstrations |

`python3 -m unittest` lance les 30 tests. La plupart passent par les pages, comme le ferait une personne.

## Contact

Quelque chose comme cela aiderait votre entreprise ? [Écrivez-nous](https://fastifo.com/contact).

© 2026 Fastifo. Vous pouvez lire et exécuter ce code pour juger de notre travail. Pour tout autre usage, [demandez-nous](LICENSE).
