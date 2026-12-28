import pytest

from train.scripts.train_yolo_food import parse_results, prepare_split, validate_dataset


@pytest.fixture
def data(tmp_path):
    config = tmp_path / 'data.yaml'
    config.write_text(f'path: {tmp_path}\ntrain: images/train\nval: images/val\nnc: 2\nnames:\n  0: 米饭\n  1: 炒面\n')
    for category, split in enumerate(('train', 'val')):
        images = tmp_path / 'images' / split
        labels = tmp_path / 'labels' / split
        images.mkdir(parents=True)
        labels.mkdir(parents=True)
        for i in range(5):
            # 第 0 张模拟同一餐在两个类别目录里分别标框。
            (images / f'{i}.jpg').write_bytes(bytes([i, category if i else 0]))
            (labels / f'{i}.txt').write_text(f'{category} 0.5 0.5 0.3 0.4')
    return config


@pytest.mark.parametrize('bad', ['', '2 .5 .5 1 1', '0 nan .5 .2 .2', '0 .1 .1 .9 .9', '0.5 .5 .5 .3 .3', None])
def test_invalid_label(data, bad):
    label = data.parent / 'labels/train/1.txt'
    if bad is None:
        label.unlink()
    else:
        label.write_text(bad)
    assert validate_dataset(data)['errors']


def test_split(data):
    pytest.importorskip('yaml')
    run = data.parent / 'run'
    cfg = prepare_split(run, data, validate_dataset(data))
    stats = validate_dataset(cfg)
    assert not stats['errors']
    assert stats['boxes'] == 10
    assert stats['splits']['train']['images'] == 7
    assert stats['splits']['val']['images'] == 2
    assert len({p.read_bytes() for p in run.rglob('*.jpg')}) == 9


def test_best_epoch(tmp_path):
    (tmp_path / 'results.csv').write_text(
        'epoch, metrics/mAP50(B), metrics/mAP50-95(B), metrics/precision(B), metrics/recall(B)\n'
        '1,.6,.4,.3,.2\n2,.7,.3,.4,.1\n'
    )
    result = parse_results(tmp_path)
    assert result['best']['epoch'] == 1
    assert result['last']['epoch'] == 2
