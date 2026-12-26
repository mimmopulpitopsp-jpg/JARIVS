# Riconoscimento della voce

Il file `ecapa.onnx` contiene i pesi di [SpeechBrain ECAPA-TDNN VoxCeleb](https://huggingface.co/speechbrain/spkrec-ecapa-voxceleb) nella [conversione ONNX di Equivl](https://huggingface.co/Pawls2theWall/equivl-ecapa-voxceleb-onnx/tree/4393ad2afd9af3621bcf602ac49e380c9de8306b). Il file originale `model_fp16.onnx` è stato rinominato. La licenza è [Apache 2.0](LICENSE.txt).

SHA-256 del modello `c59760b0a30dd905e3757cbb9ddf5dde22f9a099dc3e74de77c263cbb202e67c`.

Ravanelli, M. et al. (2021). [SpeechBrain, a General-Purpose Speech Toolkit](https://arxiv.org/abs/2106.04624).

L'inferenza usa ONNX Runtime su CPU. La voce viene confrontata localmente con i profili volontari. La somiglianza non prova l’identità della persona.
