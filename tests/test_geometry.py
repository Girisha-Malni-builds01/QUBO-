from src.models import Container, Package, Placement
from src.geometry import orientations, overlaps, within_bounds

def test_orientation_count_and_rotation_permission():
    p=Package("A",2,3,4,1,True)
    assert len(orientations(p)) == 6
    q=Package("B",2,3,4,1,False)
    assert orientations(q) == [(2,3,4)]

def test_duplicate_orientations_removed():
    p=Package("A",2,2,4,1,True)
    assert len(orientations(p)) == 3

def test_touching_is_not_overlap():
    a=Placement("A",0,0,0,10,10,10)
    b=Placement("B",10,0,0,10,10,10)
    assert not overlaps(a,b)

def test_positive_intersection_is_overlap():
    a=Placement("A",0,0,0,10,10,10)
    b=Placement("B",9,0,0,10,10,10)
    assert overlaps(a,b)

def test_boundary():
    c=Container("C",100,100,100,100)
    assert within_bounds(c,Placement("A",90,0,0,10,10,10))
    assert not within_bounds(c,Placement("A",91,0,0,10,10,10))
