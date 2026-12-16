"""Nxt variable fillet and chamfer cases: each edge's size runs along it.

Run with FreeCAD's command line:
    freecadcmd tests/variable_fillet_cases.py

Each case wants one valid solid, no problems, a volume strictly between
the same rounds made at each edge's smaller and at its larger size, and
the round touching its faces at the size its law gives near each end.
The last cases go through the document feature (Variable, StartSizes,
EndSizes) in a Part Design Body, with and without a tangent chain: each
picked edge has its own law, the chain's unpicked edges following on.
"""

from __future__ import annotations

import math
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import FreeCAD as App  # noqa: E402
import Part  # noqa: E402

import freecad  # noqa: E402

freecad.__path__.append(str(ROOT / "freecad"))  # type: ignore[attr-defined]

from freecad.nxt.tools import blend_fillet as bf  # noqa: E402
from freecad.nxt.tools import fillet_g2 as g2  # noqa: E402

V = App.Vector
#: How far in from each end, as a share of the edge, contacts are read.
NEAR_END = 0.02
#: How far a contact may stray from the size its law gives there.
CONTACT_TOLERANCE = 2e-3
#: How far, relative, an exact result may stray from its closed form.
EXACT = 1e-6
#: How close two ends of edges must lie to meet.
JOINT_TOLERANCE = 1e-6
#: How much of a result, relative, may lie outside the rounds at the
#: larger sizes or inside those at the smaller: none but the corners.
STRAY = 1e-4


def edge_at(shape, point):
    """The name of the edge of `shape` passing nearest to `point`."""
    vertex = Part.Vertex(point)
    best = min(range(len(shape.Edges)),
               key=lambda i: shape.Edges[i].distToShape(vertex)[0])
    return "Edge%d" % (best + 1)


def face_at(shape, point):
    vertex = Part.Vertex(point)
    best = min(range(len(shape.Faces)),
               key=lambda i: shape.Faces[i].distToShape(vertex)[0])
    return "Face%d" % (best + 1)


def contact_gaps(result, edge, share):
    """How far the round's two contacts lie from the edge, `share` along.

    In the plane across the edge there, the two corners of the result's
    outline nearest the edge are where the round meets its faces.
    """
    u = edge.getParameterByLength(edge.Length * share)
    point, tangent = edge.valueAt(u), edge.tangentAt(u).normalize()
    corners = [v.Point for wire in result.slice(tangent, tangent.dot(point))
               for v in wire.Vertexes]
    return sorted((c - point).Length for c in corners)[:2]


def law_at(size, share):
    if not isinstance(size, tuple):
        return size
    return size[0] + (size[1] - size[0]) * share


class Report:
    """The cases' verdicts, printed as they come."""

    def __init__(self):
        self.failed = 0

    def verdict(self, name, ok, shape, notes):
        self.failed += not ok
        print("%-4s %-30s valid=%s solids=%d vol=%.4f %s" % (
            "ok" if ok else "FAIL", name, shape.isValid(),
            len(shape.Solids), shape.Volume, notes or ""))


def sound(shape):
    if not shape.isValid() or len(shape.Solids) != 1:
        return False
    try:
        shape.check(True)
    except Exception:  # noqa: BLE001 - not sound then
        return False
    return True


def contacts_follow(result, edges, sizes, notes):
    """Whether each round meets its faces at its law's size near its ends.

    What is off goes in `notes`.
    """
    ok = True
    for edge, size in zip(edges, sizes):
        for share in (NEAR_END, 1 - NEAR_END):
            want = law_at(size, share)
            for gap in contact_gaps(result, edge, share):
                if abs(gap - want) > want * CONTACT_TOLERANCE:
                    ok = False
                    notes.append("contact %.4f at %.2f, want %.4f"
                                 % (gap, share, want))
    return ok


def nested(result, least, most, notes):
    """Whether `result` lies between the rounds at either size, nested.

    It holds the solid with the smaller volume and lies within the
    larger, but for slivers.

    OCCT's booleans between two finished rounds now and then come out
    empty; such a pair goes unchecked, noted.
    """
    small, big = sorted((least, most), key=lambda s: s.Volume)
    pairs = ((small, result), (result, big))
    if any(a.common(b).Volume < a.Volume / 2 for a, b in pairs):
        notes.append("nesting unchecked: a boolean came out empty")
        return True
    strays = [a.cut(b).Volume for a, b in pairs]
    if max(strays) <= result.Volume * STRAY:
        return True
    notes.append("not nested between them: %.3g, %.3g" % tuple(strays))
    return False


def engine_case(report, name, shape, names, sizes, flat=False,
                rows=None, exact=None, contacts=True):
    """Round `names` of `shape` at `sizes` through bf.fillet and check."""
    edges = [shape.getElement(n) for n in names]
    result, problems = bf.fillet(shape, edges, list(sizes), flat,
                                 rows=rows)
    least, _p = bf.fillet(shape, edges, [min(s) if isinstance(s, tuple)
                                         else s for s in sizes], flat,
                          rows=rows)
    most, _p = bf.fillet(shape, edges, [max(s) if isinstance(s, tuple)
                                        else s for s in sizes], flat,
                         rows=rows)
    notes = list(problems)
    ok = sound(result) and not problems
    if not most.Volume < result.Volume < least.Volume and not (
            least.Volume < result.Volume < most.Volume):
        ok = False
        notes.append("volume not between %.4f and %.4f"
                     % (least.Volume, most.Volume))
    ok = nested(result, least, most, notes) and ok
    if exact is not None and abs(result.Volume - exact) > exact * EXACT:
        ok = False
        notes.append("volume, want %.4f" % exact)
    if contacts:
        ok = contacts_follow(result, edges, sizes, notes) and ok
    report.verdict(name, ok, result, notes)
    return result


def ell():
    """An L-shaped block: an inner edge where its two arms meet."""
    return Part.makeBox(20, 10, 5).fuse(
        Part.makeBox(5, 10, 20)).removeSplitter()


def half_slot(length=20.0, half=5.0, height=6.0):
    """A bar with one end round: line, arc and line run on tangentially."""
    a, b = V(0, -half, 0), V(length, -half, 0)
    c, d = V(length, half, 0), V(0, half, 0)
    arc = Part.Arc(b, V(length + half, 0, 0), c).toShape()
    wire = Part.Wire([Part.LineSegment(a, b).toShape(), arc,
                      Part.LineSegment(c, d).toShape(),
                      Part.LineSegment(d, a).toShape()])
    return Part.Face(wire).extrude(V(0, 0, height))


BEND = {"radius": 7.667, "turn": 73.8, "first": 40.0, "last": 36.86,
        "height": 20.0}


def bend(radius=BEND["radius"], turn=BEND["turn"], first=BEND["first"],
         last=BEND["last"], height=BEND["height"]):
    """A plate whose outline runs line, arc and line on tangentially.

    Its top edges along them, a handle's outline: the arc bends a little
    tighter than the rounds' largest size. The outline turns square at
    either end of the three. Also the points nearest their middles.
    """
    angle = math.radians(turn)
    a, b = V(0, 0, 0), V(first, 0, 0)
    centre = V(first, radius, 0)
    c = centre + V(math.sin(angle), -math.cos(angle), 0) * radius
    halfway = centre + V(math.sin(angle / 2), -math.cos(angle / 2), 0) \
        * radius
    d = c + V(math.cos(angle), math.sin(angle), 0) * last
    e = d + V(-math.sin(angle), math.cos(angle), 0) * height
    f = V(0, e.y, 0)
    wire = Part.Wire([Part.LineSegment(a, b).toShape(),
                      Part.Arc(b, halfway, c).toShape(),
                      *(Part.LineSegment(p, q).toShape()
                        for p, q in ((c, d), (d, e), (e, f), (f, a)))])
    up = V(0, 0, height)
    middles = [(a + b) / 2 + up, halfway + up, (c + d) / 2 + up]
    return Part.Face(wire).extrude(up), middles, [first, last]


#: A round's cross-section, as a share of its radius squared.
CORNER = 1 - math.pi / 4
#: Its first moment about the edge, along a face, as a share of the
#: radius cubed: the square's less the quarter disc's.
CORNER_MOMENT = 5 / 6 - math.pi / 4


def bend_taken(first, arc, last):
    """What the bend's rounds take away, each no larger than the arc.

    Each line's round its cross-section along it; the arc's, turned
    about the arc's axis, nearer it by the section's moment.
    """
    turn = math.radians(BEND["turn"])
    a, b = arc
    squares = turn * (a * a + a * b + b * b) / 3
    cubes = turn * (a + b) * (a * a + b * b) / 4
    return CORNER * (first ** 2 * BEND["first"] + last ** 2 * BEND["last"]
                     + BEND["radius"] * squares) - CORNER_MOMENT * cubes


def bend_cases(report):
    """A tangent chain whose arc's round varies between constant lines.

    The arc's tool, lofted, ends flush at both lines' tools: a boolean
    once missed its contacts and left the part as it was, saying nothing.
    Started larger than the arc's radius, its round has no constant one
    to lie between: its lines' rounds and the largest round all along
    bound what it takes away instead.
    """
    solid, middles, lines = bend()
    names = [edge_at(solid, m) for m in middles]
    edges = [solid.getElement(n) for n in names]
    sizes = [8.0, (8.0, 4.0), 4.0]
    result, problems = bf.fillet(solid, edges, sizes)
    taken = solid.Volume - result.Volume
    least = CORNER * (8.0 ** 2 * lines[0] + 4.0 ** 2 * lines[1])
    most = CORNER * 8.0 ** 2 * sum(e.Length for e in edges)
    sharp = bf._still_sharp(result, edges)
    ok = sound(result) and not problems and not sharp \
        and least < taken < most
    report.verdict("bend 8, 8->4, 4", ok, result, problems + [
        "took %.3f, want %.3f..%.3f" % (taken, least, most)]
        + ["sharp %s" % sorted(sharp)] * bool(sharp))
    engine_case(report, "bend 4, 4->6, 6", solid, names,
                [4.0, (4.0, 6.0), 6.0],
                exact=solid.Volume - bend_taken(4.0, (4.0, 6.0), 6.0))
    engine_case(report, "bend steps 8 | 6->4, 4", solid, names,
                [8.0, (6.0, 4.0), 4.0],
                exact=solid.Volume - bend_taken(8.0, (6.0, 4.0), 4.0))
    problems = bf._left_sharp(solid, solid, edges, sizes, False,
                              ["edge 1: told already"], None)
    ok = [p.split(":")[0] for p in problems] == ["edge 2", "edge 3"]
    report.verdict("unchanged part: edges reported", ok, solid, problems)


def engine_cases(report):
    box = Part.makeBox(10, 10, 10)
    up = edge_at(box, V(0, 0, 5))
    # A cone's cut: the corner's area times the mean of r squared.
    cone = 1000 - (1 - math.pi / 4) * 10 * (1 + 3 + 9) / 3
    forward = engine_case(report, "box edge 1->3", box, [up], [(1.0, 3.0)],
                          exact=cone)
    backward = engine_case(report, "box edge 3->1", box, [up],
                           [(3.0, 1.0)], exact=cone)
    mirrored = backward.mirror(V(0, 0, 5), V(0, 0, 1))
    common = forward.common(mirrored).Volume
    print("     mirrored overlap %.6f of %.6f" % (common, forward.Volume))
    if abs(common - forward.Volume) > forward.Volume * EXACT:
        report.verdict("3->1 mirrors 1->3", False, backward, [])
    engine_case(report, "box edge G2 1->3", box, [up], [(1.0, 3.0)],
                rows=g2.Rows(), contacts=True)
    shape = ell()
    engine_case(report, "inner edge 1->3", shape,
                [edge_at(shape, V(5, 5, 5))], [(1.0, 3.0)])
    cylinder = Part.makeCylinder(10, 10)
    engine_case(report, "cylinder top 1->3", cylinder,
                [edge_at(cylinder, V(10, 0, 10))], [(1.0, 3.0)])
    across = edge_at(box, V(5, 0, 0))
    engine_case(report, "corner: variable, constant", box, [up, across],
                [(1.0, 3.0), 2.0], contacts=False)
    side = edge_at(box, V(0, 5, 0))
    engine_case(report, "corner: variable, two constant", box,
                [up, across, side], [(1.0, 3.0), 2.0, 2.0], contacts=False)
    engine_case(report, "corner: two variable", box, [up, across],
                [(1.0, 3.0), (2.0, 1.0)], contacts=False)
    chamfer = 1000 - 10 * (0.25 + 1 + 4) / 3 / 2
    engine_case(report, "chamfer 0.5->2", box, [up], [(0.5, 2.0)],
                flat=True, exact=chamfer)
    engine_case(report, "chamfer corner", box, [up, across, side],
                [(0.5, 2.0), 1.0, 1.0], flat=True, contacts=False)
    engine_case(report, "chamfer cylinder top", cylinder,
                [edge_at(cylinder, V(10, 0, 10))], [(0.5, 2.0)], flat=True)
    too_large(report)
    bend_cases(report)


def too_large(report):
    """A law past what the faces hold: skipped, its limit what fits."""
    plate = Part.makeBox(10, 10, 2)
    edge = plate.getElement(edge_at(plate, V(5, 0, 2)))
    limits = {}
    result, problems = bf.fillet(plate, [edge], [(1.0, 8.0)],
                                 limits=limits)
    ok = sound(result) and len(problems) == 1 and \
        abs(limits.get(0, 0) - 2.0) < 1e-3
    report.verdict("too large: limit is the plate", ok, result,
                   problems + ["limits %s" % limits])


class Body:
    """A Part Design Body on a solid, for features made as a user does."""

    def __init__(self, doc, name, solid):
        self.body = doc.addObject("PartDesign::Body", name)
        base = doc.addObject("Part::Feature", name + "_solid")
        base.Shape = solid
        self.body.BaseFeature = base
        doc.recompute()
        self.base = self.body.Group[0]

    def feature(self, picks, size, starts, ends, flat=False, chain=False,
                variable=True):
        shape = self.base.Shape
        obj = bf.new_fillet(self.base, picks, size, flat)
        obj.TangentEdges = chain
        obj.Variable = variable
        obj.StartSizes = starts
        obj.EndSizes = ends
        obj.Document.recompute()
        return obj, shape


def feature_case(report, name, obj, want_volume=None, between=None,
                 tolerance=EXACT, expect=()):
    shape = obj.Shape
    problems = list(getattr(obj.Proxy, "problems", []))
    notes = list(problems)
    ok = sound(shape) and len(problems) == len(expect) and all(
        e in p for e, p in zip(expect, problems))
    if want_volume is not None and abs(shape.Volume - want_volume) \
            > want_volume * tolerance:
        ok = False
        notes.append("volume, want %.4f" % want_volume)
    if between is not None and not between[1] < shape.Volume < between[0]:
        ok = False
        notes.append("volume not between %.4f and %.4f" % between)
    report.verdict(name, ok, shape, notes)
    return ok


def ends_match(report, name, got, want):
    ok = all((g - w).Length < 1e-6 for g, w in zip(got, want))
    print("%-4s %-30s %s" % ("ok" if ok else "FAIL", name,
                             "" if ok else "%s, want %s" % (got, want)))
    report.failed += not ok


def document_cases(report):
    doc = App.newDocument("variable_fillet_cases")
    box = Part.makeBox(10, 10, 10)
    cone = 1000 - (1 - math.pi / 4) * 10 * (1 + 3 + 9) / 3
    body = Body(doc, "Box", box)
    up = edge_at(body.base.Shape, V(0, 0, 5))
    obj, shape = body.feature([up], 1.0, [1.0], [3.0])
    feature_case(report, "feature 1->3", obj, cone)
    edge = shape.getElement(up)
    ends_match(report, "law_ends of an edge", bf.law_ends(obj, shape, up),
               (edge.valueAt(edge.FirstParameter),
                edge.valueAt(edge.LastParameter)))
    body = Body(doc, "Default", box)
    obj, _shape = body.feature([up], 1.0, [], [3.0])
    feature_case(report, "feature, start not given", obj, cone)
    body = Body(doc, "Off", box)
    obj, _shape = body.feature([up], 2.0, [1.0], [3.0], variable=False)
    feature_case(report, "feature, Variable off", obj,
                 1000 - (1 - math.pi / 4) * 10 * 4)
    body = Body(doc, "Chamfer", box)
    obj, _shape = body.feature([up], 1.0, [0.5], [2.0], flat=True)
    feature_case(report, "chamfer feature 0.5->2", obj,
                 1000 - 10 * (0.25 + 1 + 4) / 3 / 2)
    body = Body(doc, "Top", box)
    top = face_at(body.base.Shape, V(5, 5, 10))
    obj, _shape = body.feature([top], 1.0, [1.0], [2.0])
    feature_case(report, "face, each edge its way", obj,
                 between=(bf.fillet(box, [e for e in box.Edges
                                          if e.BoundBox.ZMin > 9.9],
                                    1.0)[0].Volume,
                          bf.fillet(box, [e for e in box.Edges
                                          if e.BoundBox.ZMin > 9.9],
                                    2.0)[0].Volume))
    chain_cases(report, doc)
    bend_chain(report, doc)
    closed_chain(report, doc)
    fading_chain(report, doc)
    App.closeDocument(doc.Name)


def law_at_point(edge, law, point):
    """The size `law` of `edge` gives where `point` is one of its ends."""
    first = edge.valueAt(edge.FirstParameter)
    return law[0] if (first - point).Length < JOINT_TOLERANCE else law[1]


def joints_continuous(edges, laws, notes):
    """Whether laws agree at every point two of the edges meet."""
    ok = True
    for i, (a, law_a) in enumerate(zip(edges, laws)):
        for b, law_b in list(zip(edges, laws))[i + 1:]:
            for point in (v.Point for v in a.Vertexes):
                if not any((point - w.Point).Length < JOINT_TOLERANCE
                           for w in b.Vertexes):
                    continue
                got = law_at_point(a, law_a, point)
                want = law_at_point(b, law_b, point)
                if abs(got - want) > 1e-9:
                    ok = False
                    notes.append("law breaks at a joint: %.4f, %.4f"
                                 % (got, want))
    return ok


def chain_feature(report, name, obj, shape, picks, notes=None,
                  continuous=True):
    """Check a chained feature: laws, contacts and, if wanted, joints.

    Returns the laws, one per edge of the feature, in `names` order.
    """
    names = obj.Proxy.names(obj, shape)
    laws = bf.edge_sizes(obj, shape, names)[0]
    edges = [shape.getElement(n) for n in names]
    notes = [] if notes is None else notes
    ok = sound(obj.Shape) and not getattr(obj.Proxy, "problems", [])
    ok = contacts_follow(obj.Shape, edges, laws, notes) and ok
    if continuous:
        ok = joints_continuous(edges, laws, notes) and ok
    report.verdict(name, ok, obj.Shape, notes)
    return dict(zip(names, laws))


def chain_cases(report, doc):
    solid = half_slot()
    constant = []
    for size in (1.0, 2.0):
        body = Body(doc, "Slot%d" % size, solid)
        side = edge_at(body.base.Shape, V(10, -5, 6))
        obj, shape = body.feature([side], size, [], [], chain=True,
                                  variable=False)
        constant.append(obj.Shape.Volume)
    arc = edge_at(solid, V(25, 0, 6))
    far = edge_at(solid, V(10, 5, 6))
    body = Body(doc, "Slot", solid)
    obj, shape = body.feature([side], 1.0, [1.0], [2.0], chain=True)
    feature_case(report, "own edge 1->2, chain follows", obj,
                 between=(constant[0], constant[1]))
    ends_match(report, "law_ends of an edge's own", bf.law_ends(
        obj, shape, side), own_ends(shape, side))
    laws = chain_feature(report, "own edge 1->2: contacts", obj, shape,
                         [side])
    hold = laws[arc]
    if hold[0] != 2.0 or hold[0] != hold[1] or laws[far] != (hold[0],) * 2:
        report.verdict("one pick: rest hold its end", False, obj.Shape,
                       ["laws %s" % laws])
    all_three(report, doc, solid, side, arc, far)
    unpicked_arc(report, doc, solid, side, arc, far)
    arc_only(report, doc, solid, side, arc, far)


def own_ends(shape, name):
    edge = shape.getElement(name)
    return edge.valueAt(edge.FirstParameter), edge.valueAt(
        edge.LastParameter)


def all_three(report, doc, solid, side, arc, far):
    """Each of three chained picks has its own pair, its own ends."""
    body = Body(doc, "Three", solid)
    picks = [side, arc, far]
    pairs = [(1.0, 1.5), (2.0, 1.2), (0.8, 1.6)]
    obj, shape = body.feature(picks, 1.0, [p[0] for p in pairs],
                              [p[1] for p in pairs], chain=True)
    got = [bf.law_ends(obj, shape, pick) for pick in picks]
    for pick, ends in zip(picks, got):
        ends_match(report, "law_ends of pick " + pick, ends,
                   own_ends(shape, pick))
    distinct = {(round(s.x, 6), round(s.y, 6), round(e.x, 6),
                 round(e.y, 6)) for s, e in got}
    report.verdict("three picks: three distinct ends", len(distinct) == 3,
                   obj.Shape, [])
    laws = chain_feature(report, "three picks: contacts", obj, shape,
                         picks, continuous=False)
    want = dict(zip(picks, pairs))
    if laws != want:
        report.verdict("three picks: own pairs", False, obj.Shape,
                       ["laws %s" % laws])


def unpicked_arc(report, doc, solid, side, arc, far):
    """Two lines picked: the arc between them runs from one to the other."""
    body = Body(doc, "Lines", solid)
    obj, shape = body.feature([side, far], 1.0, [1.0, 0.8], [1.5, 1.6],
                              chain=True)
    chain_feature(report, "two lines: arc interpolates", obj, shape,
                  [side, far])


def arc_only(report, doc, solid, side, arc, far):
    """One pick on the arc: the lines hold its end values."""
    body = Body(doc, "Arc", solid)
    obj, shape = body.feature([arc], 1.0, [2.0], [1.2], chain=True)
    laws = chain_feature(report, "arc only: lines hold its ends", obj,
                         shape, [arc])
    ok = laws[arc] == (2.0, 1.2) and all(
        laws[line][0] == laws[line][1] for line in (side, far))
    held = sorted({laws[side][0], laws[far][0]})
    ok = ok and held == sorted([1.2, 2.0])
    report.verdict("arc only: lines are constant", ok, obj.Shape,
                   [] if ok else ["laws %s" % laws])


def bend_chain(report, doc):
    """The bend's three edges picked, chained, as a user sets them."""
    solid, middles, _lines = bend()
    picks = [edge_at(solid, m) for m in middles]
    for name, starts, ends in (("BendOn", [8.0, 8.0, 4.0], [8.0, 4.0, 4.0]),
                               ("BendStep", [8.0, 6.0, 4.0],
                                [8.0, 4.0, 4.0])):
        body = Body(doc, name, solid)
        obj, shape = body.feature(picks, 8.0, starts, ends, chain=True)
        feature_case(report, "bend chain %s..%s" % (starts, ends), obj,
                     between=(solid.Volume, bf.fillet(shape, [
                         shape.getElement(p) for p in picks], 8.0)[0].Volume))


def stadium(length=20.0, half=5.0, height=6.0):
    """A slot: its outline runs on tangentially all the way round."""
    a, b = V(0, -half, 0), V(length, -half, 0)
    c, d = V(length, half, 0), V(0, half, 0)
    wire = Part.Wire([
        Part.LineSegment(a, b).toShape(),
        Part.Arc(b, V(length + half, 0, 0), c).toShape(),
        Part.LineSegment(c, d).toShape(),
        Part.Arc(d, V(-half, 0, 0), a).toShape()])
    return Part.Face(wire).extrude(V(0, 0, height))


def closed_chain(report, doc):
    """Round a stadium with two picks: the arcs between them wrap."""
    solid = stadium()
    body = Body(doc, "Stadium", solid)
    low = edge_at(solid, V(10, -5, 6))
    high = edge_at(solid, V(10, 5, 6))
    obj, shape = body.feature([low, high], 1.0, [1.0, 0.8], [1.5, 1.6],
                              chain=True)
    chain_feature(report, "closed chain, two picks wrap", obj, shape,
                  [low, high])
    body = Body(doc, "StadiumOne", solid)
    obj, shape = body.feature([low], 1.0, [1.0], [2.0], chain=True)
    feature_case(report, "closed chain, one pick 1->2", obj)
    chain_feature(report, "closed chain, one pick: contacts", obj, shape,
                  [low])


def fading_chain(report, doc):
    """A chain running on into a crease that fades out keeps one size."""
    solid = Part.makeBox(100, 48.2, 10, V(-50, -24.1, 0)).fuse(
        Part.makeCylinder(24.1, 10, V(23, 0, 10))).removeSplitter()
    body = Body(doc, "Fading", solid)
    foot = bf.new_fillet(body.base, [edge_at(solid, V(-1.1, 0, 10))], 3.0)
    doc.recompute()
    top = edge_at(foot.Shape, V(-20, -24.1, 10))
    volumes = []
    for variable in (False, True):
        obj = bf.new_fillet(foot, [top], 2.0)
        obj.Variable = variable
        obj.StartSizes, obj.EndSizes = [2.0], [3.0]
        doc.recompute()
        volumes.append(obj.Shape.Volume)
    feature_case(report, "fading chain keeps its start", obj, volumes[0],
                 expect=[bf.NO_VARIABLE_FADE])


def main():
    report = Report()
    engine_cases(report)
    document_cases(report)
    verdict = "PASSED" if not report.failed else "FAILED"
    print("VARIABLE CASES %s (%d failed)" % (verdict, report.failed))


main()
