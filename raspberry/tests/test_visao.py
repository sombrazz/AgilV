import tempfile
import unittest
from pathlib import Path

from visao.iniciar_visao import caminhos


class InicializacaoVisaoTest(unittest.TestCase):
    def test_exige_modelo_e_servidor_sem_fallback_para_pesos_genericos(self):
        with tempfile.TemporaryDirectory() as pasta:
            root = Path(pasta)
            with self.assertRaises(FileNotFoundError):
                caminhos(root)
            (root / "servidor_visao.py").touch()
            with self.assertRaises(FileNotFoundError):
                caminhos(root)
            modelo = root / "train/runs/shapes_yolo11n/weights/best.pt"
            modelo.parent.mkdir(parents=True)
            modelo.touch()
            self.assertEqual(caminhos(root), ((root / "servidor_visao.py").resolve(), modelo.resolve()))


if __name__ == "__main__":
    unittest.main()
