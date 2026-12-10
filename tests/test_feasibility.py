from src.models import Container, Package, Placement
from src.feasibility import validate_packing

def setup():
    return (Container("C",100,100,100,100),
            [Package("A",10,10,10,5,False),Package("B",10,10,10,6,False)])

def test_valid_and_touching_placements():
    c,pkgs=setup()
    ps=[Placement("A",0,0,0,10,10,10),Placement("B",10,0,0,10,10,10)]
    assert validate_packing(c,pkgs,ps)["feasible"]

def test_overlap_detected():
    c,pkgs=setup()
    ps=[Placement("A",0,0,0,10,10,10),Placement("B",9,0,0,10,10,10)]
    r=validate_packing(c,pkgs,ps)
    assert not r["feasible"] and r["overlap_violations"] == 1

def test_weight_capacity():
    c,pkgs=setup()
    c=Container("C",100,100,100,10)
    ps=[Placement("A",0,0,0,10,10,10),Placement("B",10,0,0,10,10,10)]
    assert validate_packing(c,pkgs,ps)["weight_violation"]

def test_invalid_orientation_and_duplicate_id():
    c,pkgs=setup()
    ps=[Placement("A",0,0,0,9,10,10),Placement("A",20,0,0,10,10,10)]
    r=validate_packing(c,pkgs,ps)
    assert not r["feasible"]
    assert any("more than once" in e for e in r["errors"])

def test_empty_packing_is_feasible():
    c,pkgs=setup()
    assert validate_packing(c,pkgs,[])["feasible"]
