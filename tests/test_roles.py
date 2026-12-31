from cap_game_analysis.config import RoleConfig
from cap_game_analysis.roles import IouTracker, RoleAssigner, TrackedPerson, iou
from helpers import person


def test_iou():
    assert iou((0, 0, 10, 10), (0, 0, 10, 10)) == 1
    assert iou((0, 0, 10, 10), (20, 20, 30, 30)) == 0
    assert iou((0, 0, 10, 10), (5, 0, 15, 10)) == 1 / 3


def test_少し動いた人は同じ追跡IDで新しい人には新しいID():
    tracker = IouTracker()
    first = tracker.update(0, [person(), person(dx=200)])
    second = tracker.update(1, [person(dx=200, dy=3), person(dx=4), person(dx=400)])
    ids = {round(t.person.box[0]): t.track_id for t in second}
    assert ids[270] == first[1].track_id
    assert ids[74] == first[0].track_id
    assert ids[470] not in {t.track_id for t in first}


def test_見失いが長ければ別の人とみなす():
    tracker = IouTracker(max_gap=2)
    first = tracker.update(0, [person()])
    later = tracker.update(5, [person()])
    assert later[0].track_id != first[0].track_id


def tracked(track_id, **kw):
    return TrackedPerson(track_id, person(**kw))


def test_範囲の中で一番大きく写る人を選び範囲の外と小さい人は選ばない():
    config = RoleConfig(pitcher_roi=(0.0, 0.5, 0.5, 0.5), batter_roi=(0.5, 0.0, 0.5, 0.6), min_box_height=0.1)
    assigner = RoleAssigner(config, 1000, 400)
    big = tracked(1, box=(100, 100, 200, 390))
    small = tracked(2, box=(300, 300, 320, 330))
    batter = tracked(3, box=(600, 100, 650, 220))
    outside = tracked(4, box=(600, 300, 700, 390))
    result = assigner.assign([small, big, batter, outside])
    assert result["pitcher"].track_id == 1
    assert result["batter"].track_id == 3


def test_同じ人が範囲に残れば引き継ぎずっと大きい人が来たら乗り換える():
    config = RoleConfig(pitcher_roi=(0.0, 0.0, 1.0, 1.0), min_box_height=0.0)
    assigner = RoleAssigner(config, 1000, 1000)
    assigner.assign([tracked(1, box=(0, 0, 10, 100))])
    kept = assigner.assign([tracked(1, box=(0, 0, 10, 100)), tracked(2, box=(0, 0, 10, 140))])
    assert kept["pitcher"].track_id == 1
    switched = assigner.assign([tracked(1, box=(0, 0, 10, 100)), tracked(2, box=(0, 0, 10, 160))])
    assert switched["pitcher"].track_id == 2


def test_範囲が未指定の役割は割り当てない():
    assigner = RoleAssigner(RoleConfig(), 100, 100)
    assert assigner.assign([tracked(1)]) == {}


def test_範囲の外と小さい人は姿勢推定の対象にしない():
    config = RoleConfig(pitcher_roi=(0.0, 0.5, 0.5, 0.5), batter_roi=(0.5, 0.0, 0.5, 0.6), min_box_height=0.1)
    assigner = RoleAssigner(config, 1000, 400)
    assert assigner.eligible((100, 100, 200, 390))
    assert assigner.eligible((600, 100, 650, 220))
    assert not assigner.eligible((600, 300, 700, 390))
    assert not assigner.eligible((300, 360, 320, 380))
    assert not RoleAssigner(RoleConfig(), 1000, 400).eligible((100, 100, 200, 390))


def test_人の大きさの下限は縦の映像でも横と同じ画素数になる():
    config = RoleConfig(pitcher_roi=(0.0, 0.0, 1.0, 1.0), min_box_height=0.1)
    for size in ((1920, 1080), (1080, 1920)):
        assigner = RoleAssigner(config, *size)
        assert assigner.eligible((100, 100, 150, 210))
        assert not assigner.eligible((100, 100, 150, 205))
        assert "pitcher" in assigner.assign([tracked(1, box=(100, 100, 150, 210))])
