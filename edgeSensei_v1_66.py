##--------------------------------------------------------------------------
## ScriptName : EdgeSensai
## Contents   : edge tool pack to speed up everyday modeling task
## Author     : Joe Wu
## URL        : http://im3djoe.com
## Since      : 2024/04
## Version    : 1.0  First version for public test
##            : 1.02 fix Ring Equalizer bug
##            : 1.03 fixing SyntaxError in Maya 2020
##            : 1.04 fixed "doMenuComponentselection" error
##            : 1.5  added sharp corner, smart select short path, Connect 90, insert by Length, collapse loop to number
##            : 1.6  update arc deformer
##            : 1.61 improve unBevel with falloff, better sharp conner result
##            : 1.62 fix bug align circle loop
##            : 1.63 add quickEdgeSmooth
##            : 1.64 chatGPT clean up code
##            : 1.65 Claude optimization - dedup helpers, undo chunks, bug fixes
##            : 1.66 fix UnBevel empty-selection crash, single profile chain support,
##                   Offset no longer undoes user's last selection
## Install    : copy and paste entire code to a python script editor run it.
##              drag entire code to shelf to make a button.
##--------------------------------------------------------------------------

import maya.cmds as mc
import maya.mel as mel
import maya.OpenMaya as om
import re, math
import maya.OpenMayaUI as omui
import maya.api.OpenMaya as oma
import maya.api.OpenMayaUI as omuia

mel.eval('source "dagMenuProc"')

def _undo_chunk(func):
    """Decorator: wraps function in a single Maya undo chunk."""
    import functools
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        mc.undoInfo(openChunk=True)
        try:
            return func(*args, **kwargs)
        finally:
            mc.undoInfo(closeChunk=True)
    return wrapper



def _ls_flat(items):
    return mc.ls(items, fl=1) or []


def _to_vertices(items, **kwargs):
    return _ls_flat(mc.polyListComponentConversion(items, tv=1, **kwargs))


def _to_edges(items, **kwargs):
    return _ls_flat(mc.polyListComponentConversion(items, te=1, **kwargs))


def _to_faces(items, **kwargs):
    return _ls_flat(mc.polyListComponentConversion(items, tf=1, **kwargs))


def _to_uvs(items, **kwargs):
    return _ls_flat(mc.polyListComponentConversion(items, tuv=1, **kwargs))


def _point_pos(item, world=True):
    return mc.pointPosition(item, w=1 if world else 0)


def _move_world(item, pos):
    mc.move(pos[0], pos[1], pos[2], item, a=True, ws=True)


def _move_world_rpr(item, pos):
    mc.move(pos[0], pos[1], pos[2], item, rpr=True)


def _component_index(component):
    return component.split('[')[-1].split(']')[0]


def _dist3(a, b):
    """Euclidean distance between two 3-element sequences."""
    return math.sqrt((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2 + (a[2] - b[2]) ** 2)



def _polyinfo_int_list(info):
    return [int(i) for i in re.findall(r'\d+', info)]


def _polyinfo_component_numbers(info):
    getNumber = []
    checkNumber = ((info.split(':')[1]).split('\n')[0]).split(' ')
    for c in checkNumber:
        findNumber = ''.join([n for n in c.split('|')[-1] if n.isdigit()])
        if findNumber:
            getNumber.append(findNumber)
    return getNumber


def _polyinfo_first_numbers(item, **kwargs):
    info = mc.polyInfo(item, **kwargs)
    if not info:
        return []
    return _polyinfo_component_numbers(info[0])


def _ensure_long_attrs(node, attr_names):
    for attr in attr_names:
        if not mc.attributeQuery(attr, node=node, ex=True):
            mc.addAttr(node, at='long', ln=attr)


def _delete_if_exists(*names):
    for name in names:
        matches = mc.ls(name) or []
        if matches:
            try:
                mc.delete(matches)
            except Exception:
                pass


def _set_poly_component_mode(mesh_name, mode):
    cmd = 'doMenuComponentSelectionExt("' + mesh_name + '", "' + mode + '", 0);'
    mel.eval(cmd)


@_undo_chunk
def connectCorner():# select points
    selPoints = mc.ls(sl=1,fl=1)
    mc.ConvertSelectionToContainedEdges()
    toEdgeLoop = mc.ls(sl=1,fl=1)
    checkGrp =  getEdgeRingGroupList(toEdgeLoop)
    if len(checkGrp) == 1:
        for e in toEdgeLoop:
            listVtx = _to_vertices(e)
            for g in listVtx:
                mc.select(g)
                sharpCornerVex(toEdgeLoop[0])
            mc.select(toEdgeLoop) 
    if len(checkGrp) == 2:
        mc.polyBridgeEdge(ch=True, divisions=0, twist=0, taper=1, curveType=0, smoothingAngle=30, direction=0, sourceDirection=0, targetDirection=0)
        toMerge = mc.ls(sl=1,fl=1)
        _delete_if_exists('saveSel')
        mc.sets(name="saveSel", text= "saveSel")
        brdigeEdge= mc.ls(sl=1,fl=1)
        mc.polySelectConstraint(type=0x8000, propagate=4, m2a=10, m3a=90)
        brdigeEdgeLoop= mc.ls(sl=1,fl=1)
        mc.select(toMerge)  
        mc.ConvertSelectionToVertices()
        mc.ConvertSelectionToEdges()
        mc.select(brdigeEdgeLoop,d=1)
        gogo = mc.ls(sl=1,fl=1)
        ppData = []
        vLData = []
        sortGrp =  getEdgeRingGroupList(gogo)
        for e in sortGrp:
            pPoint,vList,cList = unBevelEdgeLoop(e)  
            ppData.append(pPoint)
            vLData.append(vList)
                
        for i in range(len(ppData)):
            mc.scale(0,0,0, vLData[i], cs=1, r=1, p= (ppData[i][0],ppData[i][1],ppData[i][2]))
                    
        mc.select(toMerge)
        mc.ConvertSelectionToVertices()
        mc.polyMergeVertex(d=0.001, am=0, ch=0)
        mc.select('saveSel')
        _delete_if_exists('saveSel')

def get_face_normal(face):
    sel_list = oma.MSelectionList()
    sel_list.add(face)
    dag_path, component = sel_list.getComponent(0)
    mfn_mesh = oma.MFnMesh(dag_path)
    it_poly = oma.MItMeshPolygon(dag_path, component)
    face_normal = it_poly.getNormal(oma.MSpace.kWorld)
    return face_normal

def find_most_similar_faces(faceX, faceY):
    max_dot_product = -1
    most_similar_faces = (None, None)
    for fx in faceX:
        normal_x = get_face_normal(fx)
        for fy in faceY:
            normal_y = get_face_normal(fy)
            dot_product = normal_x * normal_y 
            if dot_product > max_dot_product:
                max_dot_product = dot_product
                most_similar_faces = (fx, fy)
    
    return most_similar_faces


def instConnectEdge():   
    selX = mc.ls(sl=1,fl=1) 
    meshName = selX[0].split('.')[0]
    shape_nodes = mc.listRelatives(meshName, shapes=True,f=1)[0]
    edgeANo = _component_index(selX[0])
    edgeBNo = _component_index(selX[1])
    if edgeBNo > edgeANo:
        mc.polySplit(shape_nodes, ch=True, s=1, sma=0, ief=0, ep=[(int(edgeBNo), 0.5), (int(edgeANo),0.5 )])
    else:
        mc.polySplit(shape_nodes, ch=True, s=1, sma=0, ief=0, ep=[(int(edgeANo), 0.5), (int(edgeBNo),0.5 )])
    
def instConnectPoint(): 
    selX = mc.ls(sl=1,fl=1) 
    meshName = selX[0].split('.')[0]
    shape_nodes = mc.listRelatives(meshName, shapes=True,f=1)[0]
    edgeGList = []
    faceX = _to_faces(selX[0])
    faceY = _to_faces(selX[1])
    most_similar = find_most_similar_faces(faceX, faceY)
    for s in selX:
        faceA = _to_faces(s)
        getGoodFace = [item for item in faceA if item in most_similar]
        faceEdges = _to_edges(getGoodFace)
        pointEdges = _to_edges(s)
        goodEdge = [item for item in faceEdges if item in pointEdges]
        mc.polySelectConstraint(mode=2, type=0x8000, angle=30)
        getEA = mc.ls(selection=True, flatten=True)
        mc.polySelectConstraint(disable=True)
        if getEA:
            edgeGList.append(getEA[0])
        else:
            edgeGList.append(goodEdge[0])
    edgeANo = edgeGList[0].split('[')[-1].split(']')[0]
    edgeBNo = edgeGList[1].split('[')[-1].split(']')[0]
    pointA = _component_index(selX[0])
    verticesOrderA = _polyinfo_first_numbers(edgeGList[0], edgeToVertex=True)
    edgeAdirection = 0
    if pointA == verticesOrderA[1]:
        edgeAdirection = 1
    
    pointB = _component_index(selX[1])
    verticesOrderB = _polyinfo_first_numbers(edgeGList[1], edgeToVertex=True)
    edgeBdirection = 0
    if pointB == verticesOrderB[1]:
        edgeBdirection = 1
    if edgeBNo > edgeANo:
        mc.polySplit(shape_nodes, ch=True, s=1, sma=0, ief=0, ep=[(int(edgeBNo), edgeBdirection), (int(edgeANo),edgeAdirection )])
    else:
        mc.polySplit(shape_nodes, ch=True, s=1, sma=0, ief=0, ep=[(int(edgeANo), edgeAdirection), (int(edgeBNo),edgeBdirection )])

@_undo_chunk
def instConnect(): 
    cleanList = ("recordPivotData", "tempIDStore")  
    for c in cleanList:
        _delete_if_exists(c)    
    sel = mc.ls(fl=1,os=1)
    meshName = sel[0].split('.')[0]
    if sel:
        forPoints = mc.filterExpand(sm=31, expand=1)
        forEdges = mc.filterExpand(sm=32, expand=1)
        if forPoints or forEdges:
            mc.group(em=True, name='recordPivotData')
            mc.parent('recordPivotData', meshName)
            mc.setAttr("recordPivotData.translate",0,0,0)
            mc.setAttr("recordPivotData.rotate",0,0,0)
            mc.setAttr("recordPivotData.scale",1,1,1)
            mc.parent('recordPivotData',w=1)
            mc.makeIdentity(meshName, apply=1, t=1, r=1,s=1)
            if forEdges:
                if len(forEdges) == 2:
                    mc.select(sel)   
                    instConnectEdge()
                else:
                    print('select only two edges!!!')
            elif forPoints:
                if len(forPoints) > 2:
                    if mc.objExists('tempIDStore*') == 0:
                        mc.sets(meshName + ".vtx[*]", name= "tempIDStore")
                if len(forPoints) > 1: 
                    for p in range(len(sel)-1):
                        mc.select(sel[p],sel[p+1])
                        instConnectPoint()
            mc.parent(meshName, 'recordPivotData')
            mc.makeIdentity(meshName, apply=1, t=1, r=1,s=1)
            mc.parent(meshName,w=1)
            for c in cleanList:
                _delete_if_exists(c)
            mc.select(sel) 
            mc.BakeNonDefHistory()
            if forEdges:
                _set_poly_component_mode(meshName, 'edge')
            elif forPoints:
                _set_poly_component_mode(meshName, 'vertex')

@_undo_chunk
def sharpCornerGo():
    sel = mc.ls(sl=1,fl=1)
    getVexList = mc.filterExpand(ex=1, sm=31)
    getEdgeList = mc.filterExpand(ex=1, sm=32)
    meshName = sel[0].split(".")[0]
    if getVexList and len(getVexList) == 1:    
        sharpCornerVex('')
        tokens = getVexList[0].split(".")
        _set_poly_component_mode(meshName, 'vertex')
    elif getVexList and len(getVexList) > 1: 
        connectCorner()
    
    if getEdgeList and len(getEdgeList) > 2:  
        connectCorner()
    elif getEdgeList and len(getEdgeList) == 1: 
        listVtx = _to_vertices(getEdgeList)
        for g in listVtx:
            mc.select(g)
            sharpCornerVex(getEdgeList[0])
        mc.select(getEdgeList) 
        tokens = getEdgeList[0].split(".")
        _set_poly_component_mode(tokens[0], 'edge')
        mc.select(getEdgeList)
    
def sharpCornerEdge():
    selEdges = mc.ls(sl=1,fl=1)
    mc.polyBridgeEdge(ch=1, divisions=1, twist=0, taper=1, curveType=0, smoothingAngle=30, direction=0, sourceDirection=0, targetDirection=0)
    selEdges = mc.ls(sl=1,fl=1)
    rings = mc.polySelectSp(ring=1)
    mc.select(selEdges, d=1)
    midEdge = mc.ls(sl=1,fl=1)
    listVtx = _to_vertices(midEdge)
    for i in listVtx:
        mc.select(i)
        sharpCornerVex('')
    mc.select(midEdge)

def sharpCornerVex(unwantEdges):
    selPoint = mc.ls(sl=1,fl=1)
    mc.ConvertSelectionToEdges()
    if unwantEdges:
        unwantLoop = mc.ls(mc.polySelectSp(unwantEdges,loop=1,q=1),fl=1)
        mc.select(unwantLoop,d=1)
    selEdgeCheck = mc.ls(sl=1,fl=1)
    findA = ''
    findB = ''
    goSharp = 0
    if len(selEdgeCheck) == 3:
        mc.polySelectConstraint(m=2,w=1,t=0x8000)
        mc.polySelectConstraint(disable=True)
        selEdge = mc.ls(sl=1,fl=1)
        findA = selEdge[0]
        findB = selEdge[1]
        goSharp = 1
    elif len(selEdgeCheck) == 2:
        findA = selEdgeCheck[0]
        findB = selEdgeCheck[1]
        goSharp = 1
    elif len(selEdgeCheck) > 3:
        mc.select(selPoint)
    if goSharp == 1:
        #selEdgeCheck.remove(findA)
        #selEdgeCheck.remove(findB)
        #mc.select(selEdgeCheck)
        #growRingSel()
        #growRingSel()
        #unwantRing = mc.ls(sl=1,fl=1)    
        mc.select(findA,findB )
        smartLP("plus")
        smartLP("plus")
        #mc.polySelectConstraint(type=0x8000, propagate=4, m2a=180, m3a=180, ed=2)
        loopACheck = mc.ls(sl=1,fl=1)
        mc.select(findA,findB)
        edgelist = []
        vertexAB = _to_vertices([findA, findB])
        for a in loopACheck:
            checkVex = _to_vertices(a)
            for c in checkVex:
                if c in vertexAB:
                    edgelist.append(a)
        #mc.select(edgelist)
        listVtx = vtxLoopOrder(edgelist)
        checkA = angleBetweenThreeP(listVtx[1],listVtx[0],listVtx[-1])
        angleA = math.degrees(checkA)
        checkB = angleBetweenThreeP(listVtx[-2],listVtx[-1],listVtx[0])
        angleB = math.degrees(checkB)
        angleC = 180 - angleA -angleB
        distanceC = distanceBetween(listVtx[0],listVtx[-1])
        distanceA = distanceC / math.sin(math.radians(angleC)) * math.sin(math.radians(angleA))
        distanceB = distanceC / math.sin(math.radians(angleC)) * math.sin(math.radians(angleB))
        oldDistA = distanceBetween(listVtx[-2],listVtx[-1])
        oldDistB = distanceBetween(listVtx[0],listVtx[1])
        scalarB = distanceB / oldDistB 
        pA = _point_pos(listVtx[0])
        pB = _point_pos(listVtx[1])
        newP = [0,0,0]
        newP[0] = ((pB[0]-pA[0])*scalarB) + pA[0]
        newP[1] = ((pB[1]-pA[1])*scalarB) + pA[1]
        newP[2] = ((pB[2]-pA[2])*scalarB) + pA[2]
        mc.move(newP[0],newP[1],newP[2],selPoint[0], absolute = 1 )
        mc.select(selPoint)


@_undo_chunk
def iBLGo():
    number = mc.floatField("refInsertLength", q=1, v = 1)
    selEdge = mc.ls(sl=True, fl=True)
    
    if len(selEdge) == 1:
        PD_points = _to_vertices(selEdge)
        PD_coord1 = mc.pointPosition(PD_points[0])
        PD_coord2 = mc.pointPosition(PD_points[1])
        PD_distance = ((PD_coord1[0] - PD_coord2[0])**2 + (PD_coord1[1] - PD_coord2[1])**2 + (PD_coord1[2] - PD_coord2[2])**2)**0.5
        n = int(PD_distance / number)
        if n > 0:
            mc.polySelectSp(selEdge[0], ring=True)
            mc.polySplitRing(ch=True, splitType=2, divisions=n, useEqualMultiplier=True, smoothingAngle=30, fixQuads=False)
    
    elif len(selEdge) > 1:
        confirmString = mc.confirmDialog(title="Confirm", message="Warning!! More than one edge selected?", button=["Continues", "Abort"], defaultButton="Abort", cancelButton="Abort", dismissString="Abort")
        if confirmString == "Continues":
            for s in selEdge:
                PD_points = _to_vertices(s)
                PD_coord1 = mc.pointPosition(PD_points[0])
                PD_coord2 = mc.pointPosition(PD_points[1])
                PD_distance = ((PD_coord1[0] - PD_coord2[0])**2 + (PD_coord1[1] - PD_coord2[1])**2 + (PD_coord1[2] - PD_coord2[2])**2)**0.5
                n = int(PD_distance / number)
                if n > 0:
                    mc.polySelectSp(s, ring=True)
                    mc.polySplitRing(ch=True, splitType=2, divisions=n, useEqualMultiplier=True, smoothingAngle=30, fixQuads=False)
                mc.BakeNonDefHistory()

def edgeLoopSmartSelect():
    global selInitialGeo
    global storeAllEdges
    selInitialGeo = []
    storeAllEdges = []
    testAnySel = mc.ls(sl=1)
    if testAnySel:
        checkCurrentSelEdge = mc.filterExpand(sm=32)
        checkCurrentSelPoly = mc.filterExpand(sm=12)
        checkCurrentSelOther =mc.filterExpand(sm=(31,34,35) )
        if checkCurrentSelEdge:
            checkEdgeLoopGrp =  getEdgeRingGroupList(checkCurrentSelEdge)
            if len(checkEdgeLoopGrp) == 1:
                listAAA = ''
                try:
                    listAAA = vtxLoopOrder(checkCurrentSelEdge)
                except Exception:
                    pass
                if listAAA:
                    storeAllEdges = checkCurrentSelEdge
                    checkCurrentSelPoly = mc.ls(hl=1)
                    selInitialGeo.append(checkCurrentSelPoly[0])
                    _ensure_long_attrs(selInitialGeo[0], ('start', 'end', 'nearest', 'closeTo', 'firstRun'))
                    mc.setAttr((selInitialGeo[0]+'.firstRun'),0)
                    selShortestLoop()
                else:
                    mc.select(checkCurrentSelEdge)
            else:
                mc.select(checkCurrentSelEdge)
        else:
            if checkCurrentSelOther:
                checkCurrentSelPoly = mc.ls(hl=1)
            selInitialGeo.append(checkCurrentSelPoly[0])
            _set_poly_component_mode(str(checkCurrentSelPoly[0]), 'edge')
            mc.select(cl=1)
            mc.polyCrease((checkCurrentSelPoly[0]+'.e[*]'), value=0)
            _ensure_long_attrs(selInitialGeo[0], ('start', 'end', 'nearest', 'closeTo', 'firstRun'))
            mc.setAttr((selInitialGeo[0]+'.firstRun'),0)
            mc.scriptJob ( runOnce=True, event = ["SelectionChanged", selShortestLoop])
    else:
        print('no selection')
def selShortestLoop():
    global ctx
    global storeAllEdges
    global selInitialGeo
    global storeCameraPosition
    global initialList
    initialList = []
    storeAllEdges = mc.ls(sl=1,fl=1)
    listVtx = vtxLoopOrder(storeAllEdges)
    initialList = listVtx
    startID = listVtx[0].split('[')[-1].split(']')[0]
    endID = listVtx[-1].split('[')[-1].split(']')[0]
    mc.setAttr((selInitialGeo[0]+'.start'),int(startID))
    mc.setAttr((selInitialGeo[0]+'.end'),int(endID))
    view = omui.M3dView.active3dView()
    cam = om.MDagPath()
    view.getCamera(cam)
    camPath = cam.fullPathName()
    cameraTrans = mc.listRelatives(camPath,type='transform',p=True)
    storeCameraPosition = mc.xform(cameraTrans,q=1,ws=1,rp=1)
    if mc.objExists('preSelDisp')==0:
        mc.createNode("creaseSet")
        mc.rename("preSelDisp")
    mc.sets((selInitialGeo[0]+".e[*]"),remove="preSelDisp")
    mc.sets(storeAllEdges,forceElement="preSelDisp")
    mc.setAttr("preSelDisp.creaseLevel", 1)
    mc.polyOptions(dce=1)
    ctx = 'Click2dTo3dCtx'
    if mc.draggerContext(ctx, exists=True):
        mc.deleteUI(ctx)
    mc.draggerContext(ctx, ppc= liveShortPause ,rc = liveShortPause, dragCommand = liveShortMove, fnz = liveShortStop ,name=ctx, cursor='crossHair',undoMode='step')
    mc.setToolTo(ctx)

def liveShortMove():
    global selInitialGeo
    global ctx
    global screenX,screenY
    global storeCameraPosition
    global storeAllEdges
    modifiers = mc.getModifiers()
    if selInitialGeo:
        vpX, vpY, _ = mc.draggerContext(ctx, query=True, dragPoint=True)
        pos = om.MPoint()
        dir = om.MVector()
        hitpoint = om.MFloatPoint()
        omui.M3dView().active3dView().viewToWorld(int(vpX), int(vpY), pos, dir)
        pos2 = om.MFloatPoint(pos.x, pos.y, pos.z)
        checkHit = 0
        finalMesh = []
        finalX = 0
        finalY = 0
        finalZ = 0
        shortDistance = float('inf')
        distanceBetween = float('inf')
        hitFacePtr = om.MScriptUtil().asIntPtr()
        hitFace = []
        for mesh in selInitialGeo:
            selectionList = om.MSelectionList()
            selectionList.add(mesh)
            dagPath = om.MDagPath()
            selectionList.getDagPath(0, dagPath)
            fnMesh = om.MFnMesh(dagPath)
            intersection = fnMesh.closestIntersection(
            om.MFloatPoint(pos2),
            om.MFloatVector(dir),
            None,
            None,
            False,
            om.MSpace.kWorld,
            99999,
            False,
            None,
            hitpoint,
            None,
            hitFacePtr,
            None,
            None,
            None)
            if intersection:
                x = hitpoint.x
                y = hitpoint.y
                z = hitpoint.z
                finalX = x
                finalY = y
                finalZ = z
                hitFace = om.MScriptUtil(hitFacePtr).asInt()
                hitFaceName = (selInitialGeo[0] + '.f[' + str(hitFace) +']')
                cpX,cpY,cpZ = getPolyFaceCenter(hitFaceName)
                shortDistanceCheck = float('inf')
                checkCVDistance = float('inf')
                cvList = (mc.polyInfo(hitFaceName , fv=True )[0]).split(':')[-1].split('  ')
                cvListX = [x for x in cvList if x.strip()]

                for v in cvListX:
                    checkNumber = ''.join([n for n in v.split('|')[-1] if n.isdigit()])
                    if len(checkNumber) > 0:
                        cvPoint = (selInitialGeo[0] + '.vtx[' + str(checkNumber) +']')
                        cvPosition = mc.pointPosition(cvPoint)
                        checkCVDistance = math.sqrt( ((float(cvPosition[0]) - finalX)**2)  + ((float(cvPosition[1]) - finalY)**2) + ((float(cvPosition[2]) - finalZ)**2))
                        if checkCVDistance < shortDistanceCheck:
                            shortDistanceCheck = checkCVDistance
                            mostCloseCVPoint = cvPoint
                            mostCloseCVPointPos = cvPosition
                
                newID = mostCloseCVPoint.split('[')[-1].split(']')[0]
                mc.setAttr((selInitialGeo[0]+'.nearest'),int(newID))
                checkRun = mc.getAttr(selInitialGeo[0]+'.firstRun')

                if checkRun == 1:
                    checkCloseTo = mc.getAttr(selInitialGeo[0]+'.nearest')
                    checkStart = mc.getAttr(selInitialGeo[0]+'.start')
                    checkEnd = mc.getAttr(selInitialGeo[0]+'.end')
                    
                    startPosition = mc.pointPosition( (selInitialGeo[0] + '.vtx[' + str(checkStart) +']'))
                    endPosition = mc.pointPosition( (selInitialGeo[0] + '.vtx[' + str(checkEnd) +']'))
                    nearPosition = mc.pointPosition( (selInitialGeo[0] + '.vtx[' + str(checkCloseTo) +']'))

                    distA = math.sqrt( ((float(nearPosition[0]) - startPosition[0])**2)  + ((float(nearPosition[1]) - startPosition[1])**2) + ((float(nearPosition[2]) - startPosition[2])**2))
                    distB = math.sqrt( ((float(nearPosition[0]) - endPosition[0])**2)  + ((float(nearPosition[1]) - endPosition[1])**2) + ((float(nearPosition[2]) - endPosition[2])**2))
                    if distA > distB:
                        mc.setAttr((selInitialGeo[0]+'.end'),checkEnd)
                        mc.setAttr((selInitialGeo[0]+'.start'),checkStart)
                    else:
                        mc.setAttr((selInitialGeo[0]+'.end'),checkStart)
                        mc.setAttr((selInitialGeo[0]+'.start'),checkEnd)
                checkStart = mc.getAttr(selInitialGeo[0]+'.start')
                checkEnd = mc.getAttr(selInitialGeo[0]+'.end')
                checkNearest =  mc.getAttr(selInitialGeo[0]+'.nearest')
                #get shortest
                mc.select(cl=1)
                mc.sets((selInitialGeo[0]+".e[*]"),remove="preSelDisp")
                sortList = []
                if modifiers == 4: # "press Ctrl"
                    PA = (selInitialGeo[0] + '.vtx[' + str(checkEnd) +']')
                    PB = (selInitialGeo[0] + '.vtx[' + str(checkNearest) +']')
                    UVA = mc.polyListComponentConversion(PA,fv =1 ,tuv=1)
                    UVB = mc.polyListComponentConversion(PB,fv =1 ,tuv=1)
                    startUVID = UVA[0].split('[')[-1].split(']')[0]
                    endUVID = UVB[0].split('[')[-1].split(']')[0]
                    #mc.polySelect(selInitialGeo[0] , shortestEdgePathUV=(int(startUVID), int(endUVID)))
                    listShort = mc.polySelect(selInitialGeo[0] ,q=1, shortestEdgePathUV=(int(startUVID), int(endUVID)))
                    if listShort:
                        for l in listShort:
                            sortList.append(selInitialGeo[0]+'.e['+ str(l) +']' )
                else:
                    #mc.polySelect(selInitialGeo[0] , shortestEdgePath=(int(checkEnd), int(checkNearest)))
                    #maya run faster without select
                    listShort = mc.polySelect(selInitialGeo[0] ,q=1, shortestEdgePath=(int(checkEnd), int(checkNearest)))
                    if listShort:
                        for l in listShort:
                            sortList.append(selInitialGeo[0]+'.e['+ str(l) +']' )
                getC = storeAllEdges + sortList
                mc.select(getC)
                mc.sets(getC,forceElement="preSelDisp")
                if modifiers == 1: # "press Shelf"
                    liveList = mc.sets("preSelDisp",q=1)
                    liveList = mc.ls(liveList,fl=1)
                    listVtx = vtxLoopOrder(liveList)
                    checkEndID = listVtx[-1].split('[')[-1].split(']')[0]
                    extEdgeA = []
                    extEdgeB = []
                    if int(checkEndID) == checkNearest:
                        extEdgeA = mc.polyListComponentConversion(listVtx[-1],fv =1 ,te=1)
                        extEdgeB = mc.polyListComponentConversion(listVtx[-2],fv =1 ,te=1)
                    else:
                        extEdgeA = mc.polyListComponentConversion(listVtx[0],fv =1 ,te=1)
                        extEdgeB = mc.polyListComponentConversion(listVtx[1],fv =1 ,te=1)
                    extEdgeA = mc.ls(extEdgeA,fl=1)
                    extEdgeB = mc.ls(extEdgeB,fl=1)  
                    extEdge = list(set(extEdgeA) - (set(extEdgeA)-set(extEdgeB)))
                    checkExtLoop = mc.polySelectSp(extEdge,q=1, loop=1)
                    checkExtLoop = mc.ls(checkExtLoop,fl=1)
                    otherList = list(set(checkExtLoop) - set(liveList))
                    checkEdgeLoopGrp =  getEdgeRingGroupList(otherList)
                    if checkEdgeLoopGrp:
                        if len(checkEdgeLoopGrp) > 0:
                            if len(checkEdgeLoopGrp) == 1:
                                mc.sets(otherList,forceElement="preSelDisp")
                            elif  len(checkEdgeLoopGrp)> 1:
                                for c in checkEdgeLoopGrp:
                                    cvList = mc.polyListComponentConversion (c,fe=1,tv=1)
                                    cvList = mc.ls(cvList,fl=1)
                                    if (selInitialGeo[0]+'.vtx['+ str(checkNearest) +']' ) in cvList:
                                        mc.sets(c,forceElement="preSelDisp")
                            mc.select("preSelDisp", add=1)
                mc.refresh(cv=True,f=True)
def liveShortPause():
    global storeAllEdges
    global selInitialGeo
    global initialList
    checkRun = mc.getAttr(selInitialGeo[0]+'.firstRun')
    if checkRun == 0:
         mc.setAttr((selInitialGeo[0]+'.firstRun'),1)
    else:
        mc.setAttr((selInitialGeo[0]+'.firstRun'),2)
        getEdgeList = mc.ls(sl=1,fl=1)
        storeAllEdges = getEdgeList
        listVtx = vtxLoopOrder(getEdgeList)
        if len(listVtx)>0:
            listHead = listVtx[0]
            listEnd = listVtx[-1]
            if listHead in initialList:
                mc.setAttr((selInitialGeo[0]+'.start'),int(listVtx[0].split('[')[-1].split(']')[0]))
                mc.setAttr((selInitialGeo[0]+'.end'),int(listVtx[-1].split('[')[-1].split(']')[0]))

            else:
                mc.setAttr((selInitialGeo[0]+'.start'),int(listVtx[-1].split('[')[-1].split(']')[0]))
                mc.setAttr((selInitialGeo[0]+'.end'),int(listVtx[0].split('[')[-1].split(']')[0]))
        else:
            liveShortStop()
def liveShortStop():
    mc.setToolTo("moveSuperContext")
    mc.polyOptions(dce=0)
    if mc.objExists('preSelDisp'):
        mc.setAttr("preSelDisp.creaseLevel", 0)
        mc.delete('preSelDisp')
def getPolyFaceCenter(faceName):
    meshFaceName = faceName.split('.')[0]
    getNumber = _polyinfo_first_numbers(faceName, fv=1)
    centerX = 0
    centerY = 0
    centerZ = 0
    for g in getNumber:
        x,y,z = mc.pointPosition((meshFaceName + '.vtx['+g + ']'),w=1)
        centerX = centerX + x
        centerY = centerY + y
        centerZ = centerZ + z

    centerX = centerX/len(getNumber)
    centerY = centerY/len(getNumber)
    centerZ = centerZ/len(getNumber)
    return centerX,centerY,centerZ
    
def arcDone():
    global storeEdge
    global currentArcCurve
    if mc.objExists('arcCurve*'):
        arcCurveList = mc.ls( "arcCurve*", transforms =1  )
        for a in arcCurveList:
            if 'BaseWire' not in a:
                shapeNode = mc.listRelatives(a, fullPath=True )
                hist = mc.listConnections(mc.listConnections(shapeNode[0],sh=1, d=1 ) ,d=1 ,sh=1)
                mc.delete(hist,ch=1)
        mc.delete('arcCurve*')
    if len(currentArcCurve)>0:
        if mc.objExists(currentArcCurve):
            shapeNode = mc.listRelatives(currentArcCurve, fullPath=True )
            hist = mc.listConnections(mc.listConnections(shapeNode[0],sh=1, d=1 ) ,d=1 ,sh=1)
            mc.delete(hist,ch=1)
    if mc.objExists(currentArcCurve):
        mc.select(currentArcCurve)
    mc.select(storeEdge,add=1)
    _delete_if_exists(currentArcCurve + 'BaseWire')
    mc.floatSliderGrp('pSliderA' ,  e=1 ,en= 0,v=0)
    mc.floatSliderGrp('pSliderB' ,  e=1 ,en= 0,v=1)
    mc.floatSliderGrp('pSliderMid' ,  e=1 ,en= 0,v=0.5)
    mc.floatSliderGrp('dropOffSlider' ,  e=1 ,en= 0,v=0.01)
    mc.intSliderGrp('CPSlider', e=1, en=1)
    mc.button('arcEdgeRunB', e=1,en=1)
    mc.radioButtonGrp('curveType',e=1,en=1)
    mc.checkBox('snapCurve',e=1,en=1)
    mc.checkBox('evenSpace',e=1,en=1)
    mc.checkBox('cleanCurve',e=1,en=1)
    mc.checkBox('makeArc',e=1,en=1)
    
def storeLoopUp():
    global storeEdge
    global currentArcCurve
    global curveFn 
    global uPRecord
    global loopPointList
    global uPRecordForMid
    uPRecordForMid = []
    curveFn = ''
    uPRecordInit = []
    uPRecord = []
    loopPointList = []
    getCircleState, loopPointList = vtxLoopOrderCheck(storeEdge)
    curveSel = oma.MSelectionList()
    curveSel.add(currentArcCurve)
    curvePath = curveSel.getDagPath(0)
    curveFn = oma.MFnNurbsCurve(curvePath)
    for v in loopPointList:
        pos = _point_pos(v)
        pos = oma.MPoint(pos[0], pos[1], pos[2])
        u_param = curveFn.closestPoint(pos, space=oma.MSpace.kWorld)
        uPRecord.append(round(u_param[-1],4))

    if uPRecord[0] != 0:
        uPRecord.reverse()
        loopPointList.reverse()
    uPRecordForMid = list(uPRecord)

def arcEdgeLoop():
    global storeEdge
    global currentArcCurve
    currentDropOff = mc.floatSliderGrp('dropOffSlider' ,q=1,v=1)
    snapCheck = mc.checkBox('snapCurve',q = 1 ,v = 1)
    goEven = mc.checkBox('evenSpace', q=1 ,v = 1)
    conP = mc.intSliderGrp('CPSlider',q=1 , v = True )
    curveT = mc.radioButtonGrp('curveType', q=1, sl=1)
    goArc = mc.checkBox('makeArc', q=1 ,v = 1)
    cClean = mc.checkBox('cleanCurve', q=1 ,v = 1)
    selEdge = mc.filterExpand(expand=True ,sm=32)
    selCurve = mc.filterExpand(expand=True ,sm=9)
    if selCurve:
        if len(selEdge)>0 and len(selCurve)== 1:
            storeEdge = selEdge
            mc.select(selCurve,d=1)
            selMeshForDeformer = mc.ls(sl=1,o=1)
            getCircleState,listVtx = vtxLoopOrderCheck(selEdge)
            newCurve = mc.duplicate(selCurve[0], rr=1)
            mc.rename(newCurve[0],'newsnapCurve')
            currentArcCurve = 'newsnapCurve'
            mc.rebuildCurve(currentArcCurve,ch=1, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s = 100, d=1, tol=0.01)
            #check tip order
            curveTip = mc.pointOnCurve(currentArcCurve , pr = 0, p=1)
            tipA = _point_pos(listVtx[0])
            tipB = _point_pos(listVtx[-1])
            distA = math.sqrt( ((tipA[0] - curveTip[0])**2)  + ((tipA[1] - curveTip[1])**2)  + ((tipA[2] - curveTip[2])**2) )
            distB = math.sqrt( ((tipB[0] - curveTip[0])**2)  + ((tipB[1] - curveTip[1])**2)  + ((tipB[2] - curveTip[2])**2) )
            if distA > distB:
                listVtx.reverse()
            #snap to curve
            if goEven == 1:
                for q in range(len(selEdge)+1):
                    if q == 0:
                        pp = mc.pointOnCurve(currentArcCurve , pr = 0, p=1)
                        _move_world(listVtx[q] , ( pp[0], pp[1], pp[2]))
                    else:
                        pp = mc.pointOnCurve(currentArcCurve , pr = (1.0/len(selEdge)*q), p=1)
                        _move_world(listVtx[q] , ( pp[0], pp[1], pp[2]))
            else:
                sum = 0
                totalEdgeLoopLength = 0
                Llist = []
                uList = []
                pList = []
                for i in range(len(listVtx)-1):
                    pA = _point_pos(listVtx[i])
                    pB = _point_pos(listVtx[i+1])
                    checkDistance = math.sqrt( ((pA[0] - pB[0])**2)  + ((pA[1] - pB[1])**2)  + ((pA[2] - pB[2])**2) )
                    Llist.append(checkDistance)
                    totalEdgeLoopLength = totalEdgeLoopLength + checkDistance

                for j in Llist:
                    sum = sum + j
                    uList.append(sum)
                for k in uList:
                    p = k / totalEdgeLoopLength
                    pList.append(p)

                for q in range(len(selEdge)+1):
                    if q == 0:
                        pp = mc.pointOnCurve(currentArcCurve , pr = 0, p=1)
                        _move_world(listVtx[q] , ( pp[0], pp[1], pp[2]))
                    else:
                        pp = mc.pointOnCurve(currentArcCurve , pr = pList[q-1], p=1)
                        _move_world(listVtx[q] , ( pp[0], pp[1], pp[2]))
            mc.delete('newsnapCurve')
            deformerNames  = mc.wire(selMeshForDeformer, gw=0, en = 1, ce = 0, li= 0, dds = [(0,1)], dt=1, w = selCurve[0])
            mc.connectControl("dropOffSlider", (deformerNames[0]+".dropoffDistance[0]"))
            if snapCheck == 0:
                mc.setAttr((deformerNames[0] + '.dropoffDistance[0]'),1)
            else:
                mc.setAttr((deformerNames[0] + '.dropoffDistance[0]'),currentDropOff)
            currentArcCurve = selCurve[0]
            mc.select(selCurve[0])
    else:
        if selEdge:
            storeEdge = selEdge
            if cClean == 0:
                if mc.objExists('arcCurve*'):
                    arcDone()
            selMeshForDeformer = mc.ls(sl=1,o=1)
            getCircleState,listVtx = vtxLoopOrderCheck(selEdge)
            deformerNames = []
            #make nurbs curve
            if getCircleState == 0: #Arc
                if goArc == 1:
                    midP = int(len(listVtx)/2)
                    mc.move(0.01, 0, 0,selEdge[midP],r=1, cs=1 ,ls=1, wd =1)
                    p1 = _point_pos(listVtx[0])
                    p2 = _point_pos(listVtx[midP])
                    p3 = _point_pos(listVtx[-1])
                    newNode = mc.createNode('makeThreePointCircularArc')
                    mc.setAttr((newNode + '.pt1'), p1[0],  p1[1] , p1[2])
                    mc.setAttr((newNode + '.pt2'), p2[0],  p2[1] , p2[2])
                    mc.setAttr((newNode + '.pt3'), p3[0],  p3[1] , p3[2])
                    mc.setAttr((newNode + '.d'), 3)
                    mc.setAttr((newNode + '.s'), len(listVtx))
                    newCurve = mc.createNode('nurbsCurve')
                    mc.connectAttr((newNode+'.oc'), (newCurve+'.cr'))
                    mc.delete(ch=1)
                    transformNode = mc.listRelatives(newCurve, fullPath=True , parent=True )
                    mc.select(transformNode)
                    mc.rename(transformNode,'arcCurve0')
                    getNewNode = mc.ls(sl=1)
                    currentArcCurve = getNewNode[0]
                    numberP = 0
                    if curveT == 2:#nubs curve
                        numberP = int(conP) - 3
                        if numberP < 1:
                            numberP = 1
                    else:
                        numberP = int(conP) -1
                    mc.rebuildCurve(currentArcCurve,ch=1, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s= numberP, d=3, tol=0.01)
                else:
                    p1 = _point_pos(listVtx[0])
                    mc.curve(d= 1, p=p1)
                    mc.rename('arcCurve0')
                    getNewNode = mc.ls(sl=1)
                    currentArcCurve = getNewNode[0]
                    for l in range(1,len(listVtx)):
                        p2 = _point_pos(listVtx[l])
                        mc.curve(currentArcCurve, a= 1, d= 1, p=p2)
                    numberP = int(conP) -1
                    mc.rebuildCurve(currentArcCurve,ch=1, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s= numberP, d=1, tol=0.01)
            else: #circle
                p1 = _point_pos(listVtx[0])
                mc.curve(d= 1, p=p1)
                mc.rename('arcCurve0')
                getNewNode = mc.ls(sl=1)
                currentArcCurve = getNewNode[0]
                for l in range(1,len(listVtx)):
                    p2 = _point_pos(listVtx[l])
                    mc.curve(currentArcCurve, a= 1, d= 1, p=p2)
                mc.curve(currentArcCurve, a= 1, d= 1, p=p1)
                mc.closeCurve(currentArcCurve,ch=0, ps=2, rpo=1, bb= 0.5, bki=0, p=0.1)
                conP = mc.intSliderGrp('CPSlider',q=1 , v = True )
                numberP = int(conP)
                if numberP < 4:
                    numberP = 4
                    mc.intSliderGrp('CPSlider',e=1 , v = 4 )
                mc.rebuildCurve(currentArcCurve,ch=1, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s = numberP, d=3, tol=0.01)
                ###########################################################################
            mc.delete(currentArcCurve ,ch=1)
            totalEdgeLoopLength = 0;
            sum = 0
            Llist = []
            uList = []
            pList = []
            #mc.select(selEdge)
            for i in range(len(listVtx)-1):
                pA = _point_pos(listVtx[i])
                pB = _point_pos(listVtx[i+1])
                checkDistance = math.sqrt( ((pA[0] - pB[0])**2)  + ((pA[1] - pB[1])**2)  + ((pA[2] - pB[2])**2) )
                Llist.append(checkDistance)
                totalEdgeLoopLength = totalEdgeLoopLength + checkDistance
            if goEven == 1:
                avg = totalEdgeLoopLength / (len(selEdge))
                for j in range(len(selEdge)):
                    sum = ((j+1)*avg)
                    uList.append(sum)
            else:
                for j in Llist:
                    sum = sum + j
                    uList.append(sum)
            for k in uList:
                p = k / totalEdgeLoopLength
                pList.append(p)
            #snap to curve
            if snapCheck == 1:
                for q in range(len(pList)):
                    if q+1 == len(listVtx):
                        pp = mc.pointOnCurve(currentArcCurve, pr = 0, p=1)
                        _move_world(listVtx[0] , ( pp[0], pp[1], pp[2]))
                    else:
                        pp = mc.pointOnCurve(currentArcCurve , pr = pList[q], p=1)
                        _move_world(listVtx[q+1] , ( pp[0], pp[1], pp[2]))
            #convert to Bezier Curve
            mc.delete(currentArcCurve ,ch=1)
            mc.select(currentArcCurve)
            if curveT == 1:
                mc.nurbsCurveToBezier()
                if getCircleState == 1: #circle need to fix bug
                    mc.closeCurve(currentArcCurve,ch=0, ps=2, rpo=1, bb= 0.5, bki=0, p=0.1)
                    mc.closeCurve(currentArcCurve,ch=0, ps=2, rpo=1, bb= 0.5, bki=0, p=0.1)
            #wireWrap
            deformerNames  = mc.wire( selMeshForDeformer, gw=0, en = 1, ce = 0, li= 0, dds = [(0,1)], dt=1, w = currentArcCurve)
            #select controllers
            if getCircleState == 0:
                mc.setToolTo('moveSuperContext')
                degree = mc.getAttr(currentArcCurve + '.degree')
                spans = mc.getAttr(currentArcCurve + '.spans')
                numberCVs = degree + spans
                collect = []
                for x in range(int(numberCVs/3)-1):
                    g = currentArcCurve + '.cv[' + str((x+1)*3) + ']'
                    collect.append(g)
                mc.select(collect ,r=1)

            else:
                mc.select(currentArcCurve + '.cv[*]')
            cmd = 'doMenuNURBComponentSelection("' + currentArcCurve + '", "controlVertex");'
            mel.eval(cmd)
            mc.connectControl("dropOffSlider", (deformerNames[0]+".dropoffDistance[0]"))
            if snapCheck == 0:
                mc.setAttr((deformerNames[0] + '.dropoffDistance[0]'),1)
            else:
                mc.setAttr((deformerNames[0] + '.dropoffDistance[0]'),currentDropOff)
            #add to viewport even in isolate mode
            for x in range(1,5):
                mc.isolateSelect(('modelPanel' + str(x)), ado= currentArcCurve )
    storeLoopUp()
    mc.floatSliderGrp('dropOffSlider' , label = 'DropOff' ,e=1 ,en= 1)
    mc.floatSliderGrp('pSliderA' ,  e=1 ,en= 1, v=0)
    mc.floatSliderGrp('pSliderB' ,  e=1 ,en= 1, v=1)
    mc.floatSliderGrp('pSliderMid' ,  e=1 ,en= 1, v=0.5)
    mc.intSliderGrp('CPSlider',e=1,en=0)
    mc.button('arcEdgeRunB', e=1,en=0)
    mc.button('arcEdgeDoneB', e=1,en=1)
    mc.radioButtonGrp('curveType',e=1,en=0)
    mc.checkBox('snapCurve',e=1,en=0)
    mc.checkBox('evenSpace',e=1,en=0)
    mc.checkBox('cleanCurve',e=1,en=0)
    mc.checkBox('makeArc',e=1,en=0)

def makeArcSwitch():# min point for Nurbs are 4 point
    goArc = mc.checkBox('makeArc', q=1 ,v = 1)
    curveT = mc.radioButtonGrp('curveType', q=1, sl=1)
    if goArc == 0:
        mc.intSliderGrp('CPSlider', e=1, min= 4, v = 4 , fmx = 500)
    else:
        if curveT == 1:
            mc.intSliderGrp('CPSlider', e=1, min= 2, v = 3, fmx = 500)
        else:
            mc.intSliderGrp('CPSlider', e=1, min= 4, v = 4, fmx = 500)

def disableEvenSpaceCheckBox():
    snapCheck = mc.checkBox('snapCurve',q = 1 ,v = 1)
    if snapCheck == 0 :
        mc.checkBox('evenSpace', e=1 ,en=0)
    else:
        mc.checkBox('evenSpace', e=1 ,en=1)

def controlNumberSwitch():# min point for Nurbs are 4 point
    curveT = mc.radioButtonGrp('curveType', q=1, sl=1)
    getCurrentV = mc.intSliderGrp('CPSlider', q=1 ,v = 1 )
    if curveT == 2:
        mc.intSliderGrp('CPSlider', e=1, min= 4 )
        if getCurrentV < 4:
            mc.intSliderGrp('CPSlider', e=1, v= 4 )
    else:
        mc.intSliderGrp('CPSlider', e=1, min= 2 )

def loopSlideUpdate():
    global uPRecord
    global uPRecordForMid
    global loopPointList
    pASlide =     mc.floatSliderGrp('pSliderA' ,q=1, v = 1)
    pBSlide =     mc.floatSliderGrp('pSliderB' ,q=1, v = 1)
    start_old = uPRecord[0]
    end_old = uPRecord[-1]
    start_new = pASlide
    end_new = pBSlide*uPRecord[-1]
    new_values = [(start_new + (end_new - start_new) * (value - start_old) / (end_old - start_old)) for value in uPRecord]
    uPRecordForMid = list(new_values)
    for r in range(len(loopPointList)):
        newP = curveFn.getPointAtParam(new_values[r], oma.MSpace.kWorld)
        mc.move(newP[0], newP[1], newP[2], loopPointList[r], absolute=True)
        
def apply_weight(arrayX, weightX):
    min_value =     mc.floatSliderGrp('pSliderA' ,q=1, v = 1)
    max_value =     mc.floatSliderGrp('pSliderB' ,q=1, v = 1)
    result = []
    for i, x in enumerate(arrayX):
        normalized_distance = i / (len(arrayX) - 1)
        if weightX < 0.5:
            shift_factor = (0.5 - weightX) * (1 - (normalized_distance ** 2))
            new_value = x * (1 - shift_factor) + min_value * shift_factor
        elif weightX > 0.5:
            shift_factor = (weightX - 0.5) * (normalized_distance ** 2)
            new_value = x + (max_value - x) * shift_factor
        else:
            new_value = x
        result.append(new_value)
    return result

    
def loopSlideMidUpdate():
    global loopPointList
    global uPRecordForMid
    pMSlide =     mc.floatSliderGrp('pSliderMid' ,q=1, v = 1)
    new_values = (apply_weight(uPRecordForMid, pMSlide))
    for r in range(len(loopPointList)):
        newP = curveFn.getPointAtParam(new_values[r], oma.MSpace.kWorld)
        mc.move(newP[0], newP[1], newP[2], loopPointList[r], absolute=True)
                
def togglePST():
    check  = mc.checkBox("evenRoundPivotSnap", q=1, value=1)
    if check == 1:
        mc.radioButtonGrp("PivotSnapType", e=1, en=1)
    else:
        mc.radioButtonGrp("PivotSnapType", e=1, en=0)

def ringEqualizer(align_mode):
    edgeRingList = mc.ls(sl=1, fl=1)
    targetL = mc.floatField('equalizerLength', q=1, value=1)
    unwantRing = mc.ls(mc.polySelectSp(edgeRingList, q=1, ring=1), fl=1)
    mc.ConvertSelectionToFaces()
    mc.ConvertSelectionToEdgePerimeter()
    mc.select(unwantRing, d=1)
    testLoopAB = getEdgeRingGroup()

    if len(testLoopAB) != 2:
        mc.select(edgeRingList)
        return

    ringPA = _to_vertices(testLoopAB[0])

    for d in edgeRingList:
        listVtx = _to_vertices(d)
        vtxA, vtxB = listVtx[0], listVtx[1]
        # make sure vtxA really is the vertex sitting on loop A
        if vtxA not in ringPA:
            vtxA, vtxB = vtxB, vtxA

        pA = _point_pos(vtxA)
        pB = _point_pos(vtxB)
        checkDistance = math.sqrt((pA[0] - pB[0]) ** 2 +
                                  (pA[1] - pB[1]) ** 2 +
                                  (pA[2] - pB[2]) ** 2)
        if checkDistance < 1e-9:
            continue
        f = targetL / checkDistance

        if align_mode == "A":
            # loop A stays put, B end slides
            mc.scale(f, f, f, vtxB, p=[pA[0], pA[1], pA[2]], r=1)
        elif align_mode == "B":
            # loop B stays put, A end slides
            mc.scale(f, f, f, vtxA, p=[pB[0], pB[1], pB[2]], r=1)
        else:
            mid = [(pA[0] + pB[0]) / 2.0,
                   (pA[1] + pB[1]) / 2.0,
                   (pA[2] + pB[2]) / 2.0]
            mc.scale(f, f, f, vtxA, p=mid, r=1)
            mc.scale(f, f, f, vtxB, p=mid, r=1)

    mc.select(edgeRingList)
def measureLength(Where):
    selEdge = mc.ls(sl=1,fl=1)
    length = edgeLength(selEdge[0])
    output = round(length, 3)
    if Where == 'RE':
        mc.floatField('equalizerLength', e=True, v=output)
    elif Where == 'IbL':
        mc.floatField('refInsertLength', e=True, v=output)
    
def jwLockEdgeByLengthRun():
    if mc.objExists('edgeSave'):
        mc.delete('edgeSav*')
    currentV = mc.floatSliderGrp('lockEdgeSlider', q=True, v=True)
    type = mc.radioButtonGrp('lockEdgeType', q=True, sl=True)
    if type == 1:
        jwLockEdgeLengthEven()
    else:
        jwLockEdgeLength()
    mc.floatSliderGrp('lockEdgeSlider', e=True, v=currentV)

def jwLockEdgeByRatioRun():
    if mc.objExists('edgeSave'):
        mc.delete('edgeSav*')
    currentV = mc.floatSliderGrp('lockEdgeSlider', q=True, v=True)
    type = mc.radioButtonGrp('lockEdgeType', q=True, sl=True)
    if type == 1:
        jwLockEdgeRatioEven()
    else:
        jwLockEdgeRatio()
    mc.floatSliderGrp('lockEdgeSlider', e=True, v=currentV)

def jwLockEdgeLengthEven():
    lockLength = mc.floatField('lastLockEdgelength', q=True, v=True)
    jwLockEdgeRatioEven()
    jwLockEdgeLengthEvenSet(lockLength)
    mc.select(d=True)

def jwLockEdgeLengthEvenSet(targetEdgeLength):
    global polySRA
    global polySRB
    global AEdge
    global BEdge
    ADis = edgeLength(AEdge[0])
    currentW = mc.getAttr(polySRA[0] +" .weight")
    newW = currentW * targetEdgeLength / ADis
    mc.floatSliderGrp('lockEdgeSlider', e=True, v=currentW)
    mc.setAttr( (polySRA[0] + ".weight"), newW)
    ADis = edgeLength(AEdge[0])
    BDis = edgeLength(BEdge[0])
    currentW = mc.getAttr(polySRB[0]+".weight")
    newW = 1 - (ADis * (1.0 - currentW) / BDis)
    mc.setAttr( (polySRB[0] + ".weight"), newW)
    mc.floatField('lastLockEdgelength', e=True, v = targetEdgeLength)


def jwLockEdgeLength():
    global myLockEdge
    myLockEdge = []
    selectedgelock = mc.ls(sl=True)
    selectGeo = mc.ls(hl=True)
    mc.bakePartialHistory(all=True)
    lockLength = mc.floatField('lastLockEdgelength', q=True, v=True)
    length = edgeLength(selectedgelock[0])
    halfL = length / 2.0
    checkN = lockLength / halfL
    lockL = 1.0 - checkN
    if lockL > 0:
        mc.sets(name="edgeSave", text="edgeSave")
        mc.select(selectedgelock[0], r=True)
        mc.polySelectSp(ring=True)
        mc.polySplitRing(ch=0, splitType=2, divisions=1)
        locknodeLst = mc.polyDuplicateEdge(of=lockL, ch=True)
        mc.rename(locknodeLst[0], "lockEdges")
        mc.polyDelEdge(cv=True)
        mc.select('edgeSave', r=True)
        jwShortEdge('min')
        myLockEdge = mc.ls(sl=True, fl=True)
        mc.delete('edgeSave')
        mc.select(d=True)
        mc.connectControl('lockEdgeSlider', 'lockEdges.of')
    else:
        mc.select(selectedgelock[0], r=True)
        ConvertSelectionToEdgesS()
        print("length longer than current edge!") 

def jwLockEdgeRatioEven():
    mc.floatSliderGrp('lockEdgeSlider', e=True, en=1)
    global myLockEdge
    global polySRA
    global polySRB
    global AEdge
    global BEdge
    myLockEdge = []
    polySRA = []
    polySRB = []
    AEdge = []
    BEdge = []
    mc.bakePartialHistory(all=True) 
    mc.polySelectSp(ring=True)
    jwShortEdge('min')
    mc.sets(name="edgeSave", text="edgeSave")
    edgeData = jwCompondNumber()
    mc.polySelectSp(ring=True)
    polySRA = mc.polySplitRing(ch=True, splitType=0, weight=0.01, smoothingAngle=30, fixQuads=True, insertWithEdgeFlow=False, direction=1, rootEdge=int(edgeData[1]))
    mc.select('edgeSave', r=True)
    jwShortEdge('max')
    edgeData = jwCompondNumber()
    mc.polySelectSp(ring=True)
    polySRB = mc.polySplitRing(ch=True, splitType=0, weight=0.99, smoothingAngle=30, fixQuads=True, insertWithEdgeFlow=False, direction=0, rootEdge=int(edgeData[1]))
    mc.select('edgeSave', r=True)
    jwShortEdge('max')
    midEdge = mc.ls(sl=True, fl=True)
    mc.select('edgeSave', r=True)
    mc.select(midEdge, d=True)
    jwShortEdge('max')
    AEdge = mc.ls(sl=True, fl=True)
    myLockEdge = mc.ls(sl=True, fl=True)
    mc.select('edgeSave', r=True)
    mc.select(midEdge, d=True)
    mc.select(AEdge, d=True)
    BEdge = mc.ls(sl=True, fl=True)
    mc.delete('edgeSave')
    mc.select(d=True)
    jwLockEvenEdgeSetNewWeight()


def ConvertSelectionToEdgesS():
    mc.ConvertSelectionToEdges()
    current = mc.ls(sl=True)
    if current:
        tokens = current[0].split(".")
        mc.selectType(edge=True)
        mc.select(tokens[0], r=True, ne=True)
        mc.select(current, r=True)
        _set_poly_component_mode(tokens[0], 'edge')

def jwLockEdgeRatio():
    global myLockEdge
    myLockEdge = []
    selectedgelock = mc.ls(sl=True)
    selectGeo = mc.ls(hl=True)
    mc.sets(name="edgeSave", text="edgeSave")
    mc.bakePartialHistory(all=True)
    Lock = mc.floatSliderGrp('lockEdgeSlider', q=True, v=True)
    length = edgeLength(selectedgelock[0])
    mc.polySelectSp(ring=True)
    mc.polySplitRing(ch=0, splitType=2, divisions=1)
    locknodeLst = mc.polyDuplicateEdge(of=Lock, ch=True)
    mc.rename(locknodeLst[0], "lockEdges")
    mc.polyDelEdge(cv=True)
    mc.select(selectGeo[0], r=True)
    ConvertSelectionToEdgesS()
    mc.InvertSelection()
    mc.select('edgeSave', r=True)
    jwShortEdge('min')
    myLockEdge = mc.ls(sl=True, fl=True)
    mc.delete('edgeSave')
    mc.select(d=True)
    mc.connectControl('lockEdgeSlider', 'lockEdges.of')
    
def updateLockLength():
    global myLockEdge
    length = edgeLength(myLockEdge[0])
    output = round(length, 3)
    mc.floatField('lastLockEdgelength', e=True, v=output)

def jwCompondNumber():
    startEdge = mc.ls(sl=True, fl=True)
    buffer = startEdge[0].split(".")
    Edgebuffer = buffer[1].split("[")
    getNumber = Edgebuffer[1].split("]")
    return buffer[0], getNumber[0]

def jwLockEvenEdgeSetNewWeight():
    type = mc.radioButtonGrp('lockEdgeType', q=True, sl=True)
    if type == 1:
        Lock = mc.floatSliderGrp('lockEdgeSlider', q=True, v=True)
        global polySRA
        global polySRB
        global AEdge
        global BEdge
        errorCheck = (1 - Lock) / 2.0
        if 0.001 < errorCheck < 0.4999:
            mc.setAttr((polySRA[0] +".weight"), errorCheck)
            currentW = mc.getAttr(polySRB[0]+".weight")
            ADis = edgeLength(AEdge[0])
            BDis = edgeLength(BEdge[0])
            newW = 1 - (ADis * (1.0 - currentW) / BDis)
            mc.setAttr((polySRB[0] + ".weight"), newW)
    updateLockLength()

def jwShortEdge(minmax):
    value = 0 if minmax == "max" else float('inf')
    selection = mc.ls(sl=True, fl=True)
    edges = mc.filterExpand(selection, ex=True, sm=32)
    if not edges:
        raise ValueError("No valid Edges selected!")
    targetEdge = None
    for edge in edges:
        checkEdgeLength = edgeLength(edge)
        if minmax == "max" and checkEdgeLength > value:
            value = checkEdgeLength
            targetEdge = edge
        elif minmax == "min" and checkEdgeLength < value:
            value = checkEdgeLength
            targetEdge = edge
    
    if targetEdge:
        mc.select(targetEdge)
    else:
        raise ValueError("No edge found matching the criteria.")

def edgeLength(edge):
    vertices = mc.polyListComponentConversion(edge, toVertex=True)
    vertices = mc.filterExpand(vertices, sm=31)
    length = twoVerticesDistance(vertices[0], vertices[1])
    return length

def twoVerticesDistance(vertex1, vertex2):
    v1 = _point_pos(vertex1)
    v2 = _point_pos(vertex2)
    distance = math.sqrt((v1[0] - v2[0])**2 + (v1[1] - v2[1])**2 + (v1[2] - v2[2])**2)
    return distance

def InsertMultiEdgeLoop():
    keepCheckBox = mc.checkBox('keepSpliteNumber', q=True, v=True)
    keepInsertNumber = mc.floatSliderGrp('multiInsertNo', q=True, v=True)
    selectedEdges = mc.ls(sl=True, fl=True)
    polySplitRingNodes = mc.ls(type='polySplitRing')
    mc.floatSliderGrp('multiInsertNo', e=True, v=1)
    polySRList = []
    obj = mc.ls(hl=True)
    if polySplitRingNodes:
        mc.select(obj)
        mc.delete(ch=True)
    if len(selectedEdges) == 1:
        mc.select(selectedEdges)
        mc.polySelectSp(ring=True)
        nodeLst = mc.polySplitRing(ch=True, splitType=2, divisions=1, useEqualMultiplier=True, smoothingAngle=30, fixQuads=False)
        mc.connectControl('multiInsertNo', nodeLst[0] + ".div")
        if keepCheckBox:
            mc.setAttr(nodeLst[0] + ".div", keepInsertNumber)
            mc.floatSliderGrp('multiInsertNo', e=True, v=keepInsertNumber)
    elif len(selectedEdges) > 1:
        confirmString = mc.confirmDialog(title="Confirm", message="Warning!! More than one edge selected?", button=["Continues", "Abort"], defaultButton="Abort", cancelButton="Abort", dismissString="Abort")
        if confirmString == "Continues":
            for s in selectedEdges:
                mc.select(s)
                mc.polySelectSp(ring=True)
                nodeLst = mc.polySplitRing(ch=True, splitType=2, divisions=1, useEqualMultiplier=True, smoothingAngle=30, fixQuads=False)
                polySRList.append(nodeLst[0] + ".div")
            mc.connectControl('multiInsertNo', *polySRList)
            if keepCheckBox:
                mc.floatSliderGrp('multiInsertNo', e=True, v=keepInsertNumber)
                for p in polySRList:
                    mc.setAttr(p, keepInsertNumber)
        mc.select(cl=True)
    if obj:
        cmd = 'doMenuComponentSelection("' + obj[0]  +'", "edge");'
        mel.eval(cmd)
        
def jc_closestPointOnCurve(location, curveObject):
    curve = curveObject
    tempList = om.MSelectionList()
    tempList.add(curve)
    curveObj = om.MObject()
    tempList.getDependNode(0, curveObj)
    dagpath = om.MDagPath()
    tempList.getDagPath(0, dagpath)
    curveMF = om.MFnNurbsCurve(dagpath)
    point = om.MPoint( location[0], location[1], location[2])
    prm = om.MScriptUtil()
    pointer = prm.asDoublePtr()
    om.MScriptUtil.setDouble (pointer, 0.0)
    tolerance = .001
    space = om.MSpace.kObject
    result = om.MPoint()
    result = curveMF.closestPoint (point, pointer,  0.0, space)
    parameter = om.MScriptUtil.getDouble (pointer)
    return [parameter, (result.x), (result.y), (result.z)]
    
def getPos(SX, SY):
    pos = om.MPoint()
    dir = om.MVector()
    hitpoint = om.MFloatPoint()
    omui.M3dView().active3dView().viewToWorld(int(SX), int(SY), pos, dir)
    pos2 = om.MFloatPoint(pos.x, pos.y, pos.z)
    checkCam = getCurrentCam()
    finalX = []
    finalY = []
    finalZ = []
    checkList = []
    checkList.append('refPlane')
    for mesh in checkList:
        selectionList = om.MSelectionList()
        selectionList.add(mesh)
        dagPath = om.MDagPath()
        selectionList.getDagPath(0, dagPath)
        fnMesh = om.MFnMesh(dagPath)
        intersection = fnMesh.closestIntersection(om.MFloatPoint(pos2), om.MFloatVector(dir), None, None, False, om.MSpace.kWorld, 99999, False, None, hitpoint, None, None, None, None, None)
        if intersection:
            finalX = hitpoint.x
            finalY = hitpoint.y
            finalZ = hitpoint.z
    return (finalX, finalY, finalZ)
    
def get2DPos(pointName):
    view = omuia.M3dView.active3dView()
    posInView = []
    ppos = _point_pos(pointName)
    posInView.append(view.worldToView(oma.MPoint(ppos)))
    vpos = view.worldToView(oma.MPoint(ppos))
    wx, wy, wz = getPos(vpos[0], vpos[1])
    return (wx, wy, wz)
    
def worldSpaceToImageSpace(cameraName, worldPoint):
    resWidth, resHeight = checkScreenRes()
    selList = om.MSelectionList()
    selList.add(cameraName)
    dagPath = om.MDagPath()
    selList.getDagPath(0, dagPath)
    dagPath.extendToShape()
    camInvMtx = dagPath.inclusiveMatrix().inverse()
    fnCam = om.MFnCamera(dagPath)
    mFloatMtx = fnCam.projectionMatrix()
    projMtx = om.MMatrix(mFloatMtx.matrix)
    mPoint = om.MPoint(worldPoint[0], worldPoint[1], worldPoint[2]) * camInvMtx * projMtx
    x = (mPoint[0] / mPoint[3] / 2 + 0.5) * resWidth
    y = (mPoint[1] / mPoint[3] / 2 + 0.5) * resHeight
    return [x, y]
    
def checkScreenRes():
    windowUnder = mc.getPanel(withFocus=True)
    if 'modelPanel' not in windowUnder:
        windowUnder = 'modelPanel4'
    viewNow = omui.M3dView.active3dView()
    omui.M3dView.getM3dViewFromModelEditor(windowUnder, viewNow)
    screenW = omui.M3dView.portWidth(viewNow)
    screenH = omui.M3dView.portHeight(viewNow)
    return (screenW, screenH)
    
def jwCreateRefPlane(tX, tY, tZ):
    checkCam = getCurrentCam()
    resWidth, resHeight = checkScreenRes()
    ratio = mc.getAttr('defaultResolution.deviceAspectRatio')
    mc.polyPlane(w=ratio, h=1, sx=40, sy=20, ax=(0, 0, 1), cuv=2, ch=1)
    mc.rename('refPlane')
    mc.setAttr('refPlane.visibility', 0)
    mc.parentConstraint(checkCam, 'refPlane', weight=1)
    mc.delete(constraints=True)
    mc.setAttr('refPlane.translateX', tX)
    mc.setAttr('refPlane.translateY', tY)
    mc.setAttr('refPlane.translateZ', tZ)
    head3d = mc.pointPosition('refPlane.vtx[0]')
    tail3d = mc.pointPosition('refPlane.vtx[860]')
    head2D = worldSpaceToImageSpace(checkCam, (head3d[0], head3d[1], head3d[2]))
    tail2d = worldSpaceToImageSpace(checkCam, (tail3d[0], tail3d[1], tail3d[2]))
    distanceX = tail2d[0] - head2D[0]
    distanceY = tail2d[1] - head2D[1]
    mc.setAttr('refPlane.scaleX', resWidth / distanceX * 2)
    mc.setAttr('refPlane.scaleY', resHeight / distanceY * 2)
    
def getCurrentCam():
    view = omui.M3dView.active3dView()
    cam = om.MDagPath()
    view.getCamera(cam)
    camPath = cam.fullPathName()
    cameraTrans = mc.listRelatives(camPath, type='transform', p=True)
    cameraPosition = mc.xform(cameraTrans, q=1, ws=1, rp=1)
    return cameraTrans[0]
    
def evenEdgeLoopLength(edgeList):
    listEvenVtx = vtxLoopOrder(edgeList)
    _delete_if_exists('tempEvenCurve')
    mc.select(edgeList)
    mc.polyToCurve(form=2, degree=1, conformToSmoothMeshPreview=1)
    mc.rename('tempEvenCurve')
    curveCVs =mc.ls('tempEvenCurve.cv[*]',fl=1)
    posCurve = mc.xform(curveCVs[0], a=1,ws=1, q=1, t=1)
    posEdge = mc.xform(listEvenVtx[0], a=1,ws=1, q=1, t=1)
    if posCurve == posEdge:
        pass
    else:
        listEvenVtx = listEvenVtx[::-1]
    mc.rebuildCurve('tempEvenCurve',ch=0, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s = 0 , d=1, tol=0)
    mc.rebuildCurve('tempEvenCurve',ch=0, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s = 0 , d=1, tol=0)
    if len(curveCVs)< 4:
        mc.delete( 'tempEvenCurve.cv[1]', 'tempEvenCurve.cv[3]')
        curveCVs =mc.ls('tempEvenCurve.cv[*]',fl=1)
    for i in range(len(curveCVs)):
        pos = mc.xform(curveCVs[i], a=1,ws=1, q=1, t=1)
        mc.xform(listEvenVtx[i], a=1, ws=1, t = (pos[0],pos[1],pos[2]) )
    mc.delete('tempEvenCurve')
    
@_undo_chunk
def edgeLoopFastSmoothGo():
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    for e in sortGrp:
        edgeLoopFastSmooth(e)
    meshName = edgeLoopSel[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)

def edgeLoopFastSmooth(flatList):
    cleanGuildObj()
    listVtx = vtxLoopOrder(flatList)
    mc.select(flatList)
    mc.polyToCurve(form=0, degree=1, conformToSmoothMeshPreview=1,)
    mc.rename('newguildcurve')
    mc.delete('newguildcurve',  e=1, ch=1)
    cmd = 'modifySelectedCurves smooth 1 0;'
    mel.eval(cmd)
    xA, yA, zA = _point_pos(listVtx[0])
    xA =  round(xA,3)
    yA =  round(yA,3)
    zA =  round(zA,3)
    xC, yC, zC = _point_pos('newguildcurve.cv[0]')
    xC =  round(xC,3)
    yC =  round(yC,3)
    zC =  round(zC,3)
    if xA == xC and yA == yC and zA == zC:
       pass
    else:
        listVtx.reverse()
    for i in range(1,len(listVtx)-1):
        xD, yD, zD = mc.pointPosition('newguildcurve.cv['+str(i)+']',w=1)
        _move_world(listVtx[i] , (xD, yD, zD))
    cleanGuildObj()

def updatecurvePointSmooth(mode):
    if mode == 3:
        mc.iconTextButton('button2DIcon' ,e=1 ,bgc =  [0.18,0.18,0.18] )
        mc.iconTextButton('button3DIcon' ,e=1 ,bgc =  [0.5, 0.21, 0] )
    elif mode ==2:
        mc.iconTextButton('button2DIcon' ,e=1 ,bgc =  [0.5, 0.21, 0] )
        mc.iconTextButton('button3DIcon' ,e=1 ,bgc =  [0.18,0.18,0.18] )

def smoothEdgeLoopArcGo(level):
    checkMode = mc.iconTextButton('button2DIcon' ,q=1 ,bgc = 1 )
    if checkMode[2] > 0:
        edgeLoopPointSmoothGo(level)
    else:
        smoothEdgeLoopFromCamGo(level)

def smoothEdgeLoopFromCamGo(level):
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    for e in sortGrp:
        smoothEdgeLoopFromCam(e,level)
    meshName = edgeLoopSel[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)

def smoothEdgeLoopFromCam(flatList,level):
    numberPoint = level
    cleanGuildObj()
    listVtx = vtxLoopOrder(flatList)
    checkCam = getCurrentCam()
    closetP2Cam = []
    shortDistance = float('inf')
    cameraPosition = mc.xform(checkCam, q=1, ws=1, rp=1)
    for g in listVtx:
        x, y, z = _point_pos(g)
        distanceBetween = math.sqrt((float(cameraPosition[0]) - x) ** 2 + (float(cameraPosition[1]) - y) ** 2 + (float(cameraPosition[2]) - z) ** 2)
        if distanceBetween < shortDistance:
            shortDistance = distanceBetween
            closetP2Cam = g
    tX, tY, tZ = _point_pos(closetP2Cam)
    jwCreateRefPlane(tX, tY, tZ)
    pointDict = []
    for g in listVtx:
        pos = get2DPos(g)
        pointDict.append(pos)
    mc.curve(d=1, p=[(pointDict[0][0], pointDict[0][1], pointDict[0][2]), (pointDict[-1][0], pointDict[-1][1], pointDict[-1][2])])
    mc.rename('newguildcurve')
    if numberPoint == 1:
        mc.rebuildCurve('newguildcurve', ch=0, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=1, d=3, tol=0)
        gap = int(len(listVtx) * 0.5)
        mc.select('newguildcurve.cv[1]', 'newguildcurve.cv[2]')
        nodeCluster = mc.cluster(n= 'midGrp')
        _move_world_rpr(nodeCluster[1], (pointDict[gap][0], pointDict[gap][1], pointDict[gap][2]))
    elif numberPoint == 2:
        mc.rebuildCurve('newguildcurve', ch=0, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=2, d=2, tol=0)
        gapA = int(len(listVtx) * 0.33333)
        gapB = int(len(listVtx) * 0.66666)
        _move_world_rpr('newguildcurve.cv[1]', (pointDict[gapA][0], pointDict[gapA][1], pointDict[gapA][2]))
        _move_world_rpr('newguildcurve.cv[2]', (pointDict[gapB][0], pointDict[gapB][1], pointDict[gapB][2]))
    elif numberPoint == 3:
        mc.rebuildCurve('newguildcurve', ch=0, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=3, d=2, tol=0)
        gapA = int(len(listVtx) * 0.25)
        gapB = int(len(listVtx) * 0.5)
        gapC = int(len(listVtx) * 0.75)
        _move_world_rpr('newguildcurve.cv[1]', (pointDict[gapA][0], pointDict[gapA][1], pointDict[gapA][2]))
        _move_world_rpr('newguildcurve.cv[2]', (pointDict[gapB][0], pointDict[gapB][1], pointDict[gapB][2]))
        _move_world_rpr('newguildcurve.cv[3]', (pointDict[gapC][0], pointDict[gapC][1], pointDict[gapC][2]))
    mc.delete('newguildcurve', ch=1)
    mc.move(cameraPosition[0], cameraPosition[1], cameraPosition[2], 'newguildcurve.scalePivot', 'newguildcurve.rotatePivot')
    mc.duplicate('newguildcurve')
    mc.setAttr('newguildcurve.scaleX', 0.5)
    mc.setAttr('newguildcurve.scaleY', 0.5)
    mc.setAttr('newguildcurve.scaleZ', 0.5)
    mc.setAttr('newguildcurve1.scaleX', 2)
    mc.setAttr('newguildcurve1.scaleY', 2)
    mc.setAttr('newguildcurve1.scaleZ', 2)
    mc.nurbsToPolygonsPref(polyType=1, format=3, uType=3, uNumber=1, vType=3, vNumber=1)
    loftNode = mc.loft('newguildcurve1', 'newguildcurve', ch=1, u=1, c=0, ar=1, d=3, ss=1, rn=0, po=1, rsn=True)
    mc.rename('guildMesh')
    mc.polySmooth('guildMesh', mth=0, sdt=2, ovb=1, ofb=3, ofc=0, ost=0, ocr=0, dv=2, bnr=1, c=1, kb=1, ksb=1, khe=0, kt=1, kmb=1, suv=1, peh=0, sl=1, dpe=1, ps=0.1, ro=1, ch=0)
    mc.transferAttributes('guildMesh', listVtx, transferPositions=1, searchMethod=3)
    shapesNode = mc.listRelatives(listVtx[0], shapes=True, ap=True)
    mc.delete(shapesNode, ch=1)
    cleanGuildObj()
def cleanGuildObj():
    cleanSceneList = {'refPlan*','newguildcurv*','newguildcurv*','guildMes*','baseLo*','newDeformcurv*'}
    for c in cleanSceneList:
        _delete_if_exists(c)
def edgeLoopPointSmoothGo(level):
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    for e in sortGrp:
        edgeLoopPointSmooth(e,level)
    meshName = edgeLoopSel[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)
def edgeLoopPointSmooth(flatList,level):
    checkEven = mc.checkBox('evenCurveEdgeLength', q=1,v=1)
    cleanGuildObj()
    listVtx = vtxLoopOrder(flatList)
    numberPoint = level
    distList = []
    totalDist = 0
    xA, yA, zA = _point_pos(listVtx[0])
    xB, yB, zB = _point_pos(listVtx[-1])
    mc.curve(d=1, p=[(xA, yA, zA),(xB, yB, zB)])
    mc.rename('newguildcurve')
    for i in range(len(listVtx)-1):
        xA, yA, zA = _point_pos(listVtx[i])
        xB, yB, zB = _point_pos(listVtx[i+1])
        distanceBetween = math.sqrt((xA - xB) * (xA - xB) + (yA - yB) * (yA - yB) + (zA - zB) * (zA - zB))
        distList.append(distanceBetween)
        totalDist = totalDist + distanceBetween
    if numberPoint == 1:
        mc.rebuildCurve('newguildcurve', ch=0, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=1, d=3, tol=0)
        gapA = int(len(listVtx) * 0.5)
        xA, yA, zA = _point_pos(listVtx[gapA])
        mc.select('newguildcurve.cv[1]','newguildcurve.cv[2]')
        nodeCluster = mc.cluster(n= 'midGrp')
        mc.spaceLocator(n='baseLoc')
        mc.select('baseLoc',nodeCluster[1])
        mc.matchTransform()
        _move_world_rpr(nodeCluster[1], ( xA, yA, zA))
        mc.select(nodeCluster[1],'baseLoc')
        mc.parent()
        mc.setAttr("baseLoc.scale", 1.33, 1.33, 1.33)
    elif numberPoint == 2:
        mc.rebuildCurve('newguildcurve', ch=1, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=2, d=2, tol=0)
        gapA = int(len(listVtx) * 0.33333)
        gapB = int(len(listVtx) * 0.66666)
        xA, yA, zA = _point_pos(listVtx[gapA])
        xB, yB, zB = _point_pos(listVtx[gapB ])
        _move_world('newguildcurve.cv[1]', ( xA, yA, zA))
        _move_world('newguildcurve.cv[2]', ( xB, yB, zB))
    elif numberPoint == 3:
        mc.rebuildCurve('newguildcurve', ch=0, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=3, d=2, tol=0)
        gapA = int(len(listVtx) * 0.25)
        gapB = int(len(listVtx) * 0.5)
        gapC = int(len(listVtx) * 0.75)
        xA, yA, zA = _point_pos(listVtx[gapA])
        xB, yB, zB = _point_pos(listVtx[gapB ])
        xC, yC, zC = _point_pos(listVtx[gapC ])
        _move_world('newguildcurve.cv[1]', ( xA, yA, zA))
        _move_world('newguildcurve.cv[2]', ( xB, yB, zB))
        _move_world('newguildcurve.cv[3]', ( xC, yC, zC))
    mc.rebuildCurve('newguildcurve', ch=1, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=100, d=3, tol=0)
    currentU = 0
    prV = 0
    gapDist = 1.0/(len(listVtx)-1)
    scaleV = 1/totalDist
    for j in range(len(listVtx)-2):
        if checkEven == 1:
            prV = currentU + gapDist
        else:
            prV = currentU + (scaleV * distList[j])
        currentU = prV
        xj, yj, zj = mc.pointOnCurve('newguildcurve', pr= currentU, p=1)
        _move_world(listVtx[j+1] , (xj, yj, zj))

    cleanGuildObj()

def edgeCurlRun(dir,startMode):
    global edgeCurlRunMoveCV
    global edgeCurlRunSel
    global edgeCurlRunDistList
    global startModeRecord
    startModeRecord = startMode
    modifiers = 0
    if startMode == 0:
        modifiers = mc.getModifiers()
    elif startMode == 1:
        modifiers = 1
    elif startMode == 4:
        modifiers = 4
    elif startMode == 100:
        modifiers = 0
    edgeCurlRunDistList = []
    edgeCurlRunSel = []
    edgeCurlRunMoveCV = []
    checkEndCV = []
    distList = []
    edgeSel = mc.ls(sl=1,fl=1)
    if len(edgeSel) == 1:
        mc.ConvertSelectionToVertices()
        selectsCV = mc.ls(sl=1,fl=1)
        mc.select(edgeSel)
        mc.SelectEdgeLoopSp()
        mc.ConvertSelectionToVertices()
        loopCVList = mc.ls(sl=1,fl=1)
        mc.select(selectsCV)
        mc.ConvertSelectionToEdges()
        mc.ConvertSelectionToVertices()
        surroundCV = mc.ls(sl=1,fl=1)
        commonList = list(set(surroundCV) & set(loopCVList))
        mc.select(commonList)
        mc.ConvertSelectionToContainedEdges()
        checkConnerEdge = mc.ls(sl=1,fl=1)
        if len(checkConnerEdge) == 3:
            mc.ConvertSelectionToFaces()
            checkConnerFace = mc.ls(sl=1,fl=1)
            if len(checkConnerFace)==2:
                mc.select(edgeSel)
                mc.GrowLoopPolygonSelectionRegion()
            elif len(checkConnerFace) > 2:
                mc.select(checkConnerEdge)
    else:
        mc.setToolTo( 'moveSuperContext' )
    newSel = mc.ls(sl=1,fl=1)
    getCircleState,listVtx = vtxLoopOrderCheck(newSel)
    if getCircleState == 0:
        edgeCurlRunSel = edgeSel
        cleanList = ('tempGuid*','arcCurv*','upperLo*','aimLo*','baseLo*','makeThreePointCircularAr*','tempGuideLin*')
        for c in cleanList:
            _delete_if_exists(c)
        leftCV = ''
        rightCV = ''
        view = omui.M3dView.active3dView()
        cam = om.MDagPath()
        view.getCamera(cam)
        camPath = cam.fullPathName()
        cameraTrans = mc.listRelatives(camPath,type='transform',p=True)
        CurrentCam = cameraTrans[0]
        xA, yA, zA = _point_pos(listVtx[0])
        A2D = worldSpaceToImageSpace(cameraTrans[0], (xA,yA,zA))
        xB, yB, zB = _point_pos(listVtx[-1])
        B2D = worldSpaceToImageSpace(cameraTrans[0], (xB,yB,zB))
        if A2D[0] < B2D[0]:
            leftCV = listVtx[0]
            rightCV = listVtx[-1]
        else:
            rightCV = listVtx[0]
            leftCV = listVtx[-1]
        if leftCV == listVtx[-1]:
            listVtx.reverse()
        if dir == 'L':
            listVtx.reverse()
        if len(edgeSel) == 1:
            xA, yA, zA = _point_pos(listVtx[-1])
            xB, yB, zB = _point_pos(listVtx[-2])
            distanceBetween = math.sqrt((xA - xB) * (xA - xB) + (yA - yB) * (yA - yB) + (zA - zB) * (zA - zB))
            distList.append(distanceBetween)
        elif len(edgeSel) > 2:
            distList = []
            for i in range(len(listVtx)-1):
                xA, yA, zA = _point_pos(listVtx[i])
                xB, yB, zB = _point_pos(listVtx[i+1])
                distanceBetween = math.sqrt((xA - xB) * (xA - xB) + (yA - yB) * (yA - yB) + (zA - zB) * (zA - zB))
                distList.append(distanceBetween)
        edgeCurlRunDistList = distList
        firstCV = listVtx[0]
        secCV = listVtx[1]
        thirdCV = ''
        if len(edgeSel) == 1:
            thirdCV = listVtx[2]
        else:
            thirdCV = listVtx[-1]
        edgeCurlRunMoveCV = listVtx
        if startMode != 100:
            p1 = _point_pos(firstCV)
            p2 = _point_pos(secCV)
            p3 = _point_pos(thirdCV)
            newNode = mc.createNode('makeThreePointCircularArc')
            mc.setAttr(newNode + '.pt1', p1[0], p1[1], p1[2])
            mc.setAttr(newNode + '.pt2', p2[0], p2[1], p2[2])
            mc.setAttr(newNode + '.pt3', p3[0], p3[1], p3[2])
            mc.setAttr(newNode + '.d', 3)
            mc.setAttr(newNode + '.s', 4)
            newCurve = mc.createNode('nurbsCurve')
            mc.select(cl=1)
            mc.connectAttr(newNode + '.oc', newCurve + '.cr')
            transformNode = mc.listRelatives(newCurve, fullPath=True, parent=True)
            mc.rename(transformNode, 'arcCurve')
            cmd = 'doMenuComponentSelection("' + edgeCurlRunMoveCV[0].split('.')[0] +'", "edge");'
            mel.eval(cmd)
            mc.select(edgeSel)
            mc.refresh(f=True)
            cPos = mc.getAttr( newNode +'.center')
            mc.move( cPos[0][0],  cPos[0][1],  cPos[0][2],'arcCurve.scalePivot' ,'arcCurve.rotatePivot' , a =True, ws=True)
            mc.delete(ch=1)
            circleR =  math.sqrt((p1[0] - cPos[0][0]) * (p1[0]  - cPos[0][0]) + (p1[1]  - cPos[0][1]) * (p1[1]  - cPos[0][1]) + (p1[2]  - cPos[0][2]) * (p1[2]  - cPos[0][2]))
            mc.spaceLocator(n='upperLoc')
            mc.spaceLocator(n='aimLoc')
            mc.spaceLocator(n='baseLoc')
            mc.select('upperLoc','aimLoc','baseLoc')
            mc.CenterPivot()
            mc.setAttr(('upperLoc.scale'),0.01,0.01,0.01)
            mc.setAttr(('aimLoc.scale'),0.01,0.01,0.01)
            mc.setAttr(('aimLoc.translate'),0, 1,-1)
            mc.setAttr(('upperLoc.translate'),0, 1,1)
            consNode = mc.aimConstraint('aimLoc','baseLoc',offset=[0,0,0], weight=1, aimVector=[1,0,0], upVector=[0,1,0], worldUpType='object', worldUpObject='upperLoc')
            mc.setAttr(('baseLoc.translate'),cPos[0][0], cPos[0][1], cPos[0][2])
            mc.setAttr(('aimLoc.translate'),p3[0], p3[1], p3[2])
            mc.setAttr(('upperLoc.translate'),p1[0], p1[1], p1[2])
            mc.circle( nr=(0, 0, 1), c=(0, 0, 0),r= circleR,n='tempGuide')
            mc.displaySmoothness(divisionsU=3, divisionsV=3, pointsWire=16, pointsShaded=4, polygonObject=3)
            mc.setAttr("tempGuideShape.overrideEnabled", 1)
            mc.setAttr("tempGuideShape.overrideColor",31)
            mc.select('tempGuide','baseLoc')
            mc.matchTransform()
            mc.select('baseLoc',d=1)
            mc.makeIdentity('tempGuide', apply=1, t=1,r=1,s=1)
            mc.ReverseCurve()
            mc.delete(ch=1)
            mc.move(  p2[0],   p2[1],   p2[2],'tempGuide.scalePivot' ,'tempGuide.rotatePivot' , a =True, ws=True)
        else:
            if len(edgeSel) == 1:
                mc.select(edgeSel)
            else:
                mc.select(edgeCurlRunMoveCV[0],edgeCurlRunMoveCV[1])
                mc.ConvertSelectionToContainedEdges()
            mc.polyToCurve(form=0, degree=1, conformToSmoothMeshPreview=1)
            mc.rename('tempGuide')
            mc.CenterPivot()
            mc.ReverseCurve()
            mc.delete(ch=1)
            mc.setAttr("tempGuide.scale",50,50,50)
            mc.makeIdentity('tempGuide', apply=1, t=1,r=1,s=1)
        checkLock = mc.checkBox('lockCurveEdgeLength', q=1,v=1)
        checkEven = mc.checkBox('evenCurveEdgeLength', q=1,v=1)
        if startMode == 100:
            xA, yA, zA = _point_pos('tempGuide.cv[0]')
            A2D = worldSpaceToImageSpace(cameraTrans[0], (xA,yA,zA))
            xB, yB, zB = _point_pos('tempGuide.cv[1]')
            B2D = worldSpaceToImageSpace(cameraTrans[0], (xB,yB,zB))
            if A2D[0] > B2D[0]:
                mc.select('tempGuide')
                mc.ReverseCurve()
            if dir == 'L':
                mc.select('tempGuide')
                mc.ReverseCurve()
            if checkEven == 1 and len(edgeSel) > 1:
                evenEdgeLoopLength(edgeSel)
            if checkLock == 0:
                selectionList = om.MSelectionList()
                selectionList.add('tempGuide')
                dagPath = om.MDagPath()
                selectionList.getDagPath(0, dagPath)
                omCurveOut = om.MFnNurbsCurve(dagPath)
                for m in range(1,len(edgeCurlRunMoveCV)) :
                    xK, yK, zK = _point_pos(edgeCurlRunMoveCV[m])
                    pointInSpace = om.MPoint(xK,yK,zK)
                    closestPoint = om.MPoint()
                    closestPoint = omCurveOut.closestPoint(pointInSpace)
                    _move_world(edgeCurlRunMoveCV[m] , ( closestPoint[0], closestPoint[1], closestPoint[2]))
            else:
                circleLength = mc.arclen( 'tempGuide' )
                maxU = mc.getAttr('tempGuide.maxValue')
                UScaleV = circleLength  / maxU
                if len(edgeSel) == 1:
                    xK, yK, zK = _point_pos(edgeCurlRunMoveCV[-2])
                    getU = jc_closestPointOnCurve([xK, yK, zK], 'tempGuide')[0]
                    movingDist = distList[0]
                    moveV = movingDist / UScaleV
                    newU = getU + moveV
                    xj, yj, zj = mc.pointOnCurve('tempGuide', pr= newU, p=1)
                    _move_world(edgeCurlRunMoveCV[-1] , (xj, yj, zj))
                else:
                    for m in range(1,len(edgeCurlRunMoveCV)) :
                        xK, yK, zK = _point_pos(edgeCurlRunMoveCV[m-1])
                        getU = jc_closestPointOnCurve([xK, yK, zK], 'tempGuide')[0]
                        movingDist = distList[m-1]
                        moveV = movingDist / UScaleV
                        newU = getU + moveV
                        xj, yj, zj = mc.pointOnCurve('tempGuide', pr= newU, p=1)
                        _move_world(edgeCurlRunMoveCV[m] , (xj, yj, zj))
        else:
            if checkLock == 0:
                selectionList = om.MSelectionList()
                selectionList.add('tempGuide')
                dagPath = om.MDagPath()
                selectionList.getDagPath(0, dagPath)
                omCurveOut = om.MFnNurbsCurve(dagPath)
                if checkEven == 1:
                    evenEdgeLoopLength(edgeSel)
                for m in range(1,len(edgeCurlRunMoveCV)) :
                    xK, yK, zK = _point_pos(edgeCurlRunMoveCV[m])
                    pointInSpace = om.MPoint(xK,yK,zK)
                    closestPoint = om.MPoint()
                    closestPoint = omCurveOut.closestPoint(pointInSpace)
                    _move_world(edgeCurlRunMoveCV[m] , (closestPoint[0], closestPoint[1], closestPoint[2]))
            else:
                circleLength = mc.arclen( 'tempGuide' )
                maxU = mc.getAttr('tempGuide.maxValue')
                UScaleV = circleLength  / maxU
                if len(edgeSel) == 1:
                    xK, yK, zK = _point_pos(edgeCurlRunMoveCV[-2])
                    getU = jc_closestPointOnCurve([xK, yK, zK], 'tempGuide')[0]
                    movingDist = distList[0]
                    moveV = movingDist / UScaleV
                    newU = getU + moveV
                    xj, yj, zj = mc.pointOnCurve('tempGuide', pr= newU, p=1)
                    _move_world(edgeCurlRunMoveCV[-1] , (xj, yj, zj))
                else:
                    for m in range(1,len(edgeCurlRunMoveCV)) :
                        xK, yK, zK = _point_pos(edgeCurlRunMoveCV[m-1])
                        getU = jc_closestPointOnCurve([xK, yK, zK], 'tempGuide')[0]
                        movingDist = distList[m-1]
                        moveV = movingDist / UScaleV
                        newU = getU + moveV
                        xj, yj, zj = mc.pointOnCurve('tempGuide', pr= newU, p=1)
                        _move_world(edgeCurlRunMoveCV[m] , (xj, yj, zj))
        cleanList = []
        if len(edgeSel) == 1:
            mc.select(edgeCurlRunMoveCV[-2],edgeCurlRunMoveCV[-1])
            mc.ConvertSelectionToContainedEdges()
            selNew=mc.ls(sl=1)
            cmd = 'doMenuComponentSelection("' + edgeSel[0].split('.')[0] +'", "edge");'
            mel.eval(cmd)
            mc.select(selNew)
            cleanList = ('tempGuid*','arcCurv*','upperLo*','aimLo*','baseLo*','makeThreePointCircularAr*','tempGuideLin*')
        else:
            if startMode!= 100:
                global ctx
                ctx = 'edgeCurlRun'
                if mc.draggerContext(ctx, exists=True):
                    mc.deleteUI(ctx)
                mc.draggerContext(ctx, pressCommand = edgeCurlRunPress, rc = edgeCurlRunOff, dragCommand = edgeCurlRunDrag, fnz = edgeCurlRunFnz, name=ctx, cursor='crossHair',undoMode='step')
                mc.setToolTo(ctx)
                cleanList = ('arcCurv*','upperLo*','aimLo*','baseLo*','makeThreePointCircularAr*','tempGuideLin*')
            else:
                cleanList = ('tempGuid*','arcCurv*','upperLo*','aimLo*','baseLo*','makeThreePointCircularAr*','tempGuideLin*')
            mc.select(edgeSel)
            cmd = 'doMenuComponentSelection("' + edgeSel[0].split('.')[0] +'", "edge");'
            mel.eval(cmd)
            mc.select(edgeCurlRunSel)
        for c in cleanList:
            _delete_if_exists(c)

def edgeCurlRunOff():
    lineList = ('tempGuide','tempGuideLine')
    for l in lineList:
        if mc.objExists(l):
            mc.setAttr((l + ".visibility"),0)

def edgeCurlRunDrag():
    global edgeCurlRunMoveCV
    global edgeCurlRunSel
    global screenX,screenY
    global ctx
    global currentScaleRecord
    global edgeCurlRunDistList
    global startModeRecord
    currentRotRecord = 0
    currentEnRecord = 0
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, dragPoint=True)
    screenX = vpX
    screenY = vpY
    selectionList = om.MSelectionList()
    selectionList.add('tempGuide')
    dagPath = om.MDagPath()
    selectionList.getDagPath(0, dagPath)
    omCurveOut = om.MFnNurbsCurve(dagPath)
    if currentScaleRecord > vpX:
        mc.setAttr('tempGuide.scale',1.02,1.02,1.02)
    else:
        mc.setAttr('tempGuide.scale',0.98,0.98,0.98)
    currentScaleRecord = vpX
    mc.makeIdentity('tempGuide', apply=1, t=1,r=1,s=1)
    checkLock = mc.checkBox('lockCurveEdgeLength', q=1,v=1)
    if(checkLock == 1):
        mc.setAttr("tempGuide.visibility",1)
        circleLength = mc.arclen( 'tempGuide' )
        maxU = mc.getAttr('tempGuide.maxValue')
        UScaleV = circleLength  / maxU
        for m in range(1,len(edgeCurlRunMoveCV)) :
            xK, yK, zK = _point_pos(edgeCurlRunMoveCV[m-1])
            getU = jc_closestPointOnCurve([xK, yK, zK], 'tempGuide')[0]
            movingDist = edgeCurlRunDistList[m-1]
            moveV = movingDist / UScaleV
            newU = getU + moveV
            xj, yj, zj = mc.pointOnCurve('tempGuide', pr= newU, p=1)
            _move_world(edgeCurlRunMoveCV[m] , (xj, yj, zj))
    else:
        mc.setAttr("tempGuide.visibility",1)
        for m in range(1,len(edgeCurlRunMoveCV)) :
            xK, yK, zK = _point_pos(edgeCurlRunMoveCV[m])
            pointInSpace = om.MPoint(xK,yK,zK)
            closestPoint = om.MPoint()
            closestPoint = omCurveOut.closestPoint(pointInSpace)
            _move_world(edgeCurlRunMoveCV[m] , (closestPoint[0], closestPoint[1], closestPoint[2]))
    mc.refresh(f=True)

def edgeCurlRunFnz():
    cleanList = ('tempGuid*','arcCurv*','upperLo*','aimLo*','baseLo*','makeThreePointCircularAr*','tempGuideLin*')
    for c in cleanList:
        _delete_if_exists(c)

def edgeCurlRunPress():
    global edgeCurlRunMoveCV
    global edgeCurlRunSel
    global screenX,screenY
    global ctx
    global currentScaleRecord
    currentScaleRecord = 0
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, anchorPoint=True)
    screenX = vpX
    screenY = vpY

def exitToolsLockOn():
    mc.checkBox('lockCurveEdgeLength', e=1,v=1)
    mc.checkBox('evenCurveEdgeLength', e=1,v=0)
    mc.setToolTo( 'moveSuperContext' )

def exitToolsLockOff():
    mc.checkBox('lockCurveEdgeLength', e=1,v=0)
    mc.setToolTo( 'moveSuperContext' )

def exitToolsEvenOn():
    mc.checkBox('lockCurveEdgeLength', e=1,v=0)
    mc.checkBox('evenCurveEdgeLength', e=1,v=1)
    mc.setToolTo( 'moveSuperContext' )

def exitToolsEvenOff():
    mc.checkBox('evenCurveEdgeLength', e=1,v=0)
    mc.setToolTo( 'moveSuperContext' )

def inflateGo():
    global curveGrp
    global totalLenGrp
    global ctx
    global listVtxFGrp
    global radiusBestFitGrp
    global arcGrp
    global radiusGrp
    global blendNodeList
    global ulistGrp
    global sectionNumber
    listVtxFGrp = []
    totalLenGrp = []
    ulistGrp = []
    curveGrp = []
    arcGrp = []
    radiusGrp = []
    radiusBestFitGrp = []
    blendNodeList = []
    selEdge = mc.filterExpand(expand=True, sm=32)
    if selEdge:
        _delete_if_exists('saveSelSemi')
        mc.sets(name='saveSelSemi', text='saveSelSemi')
        sortGrp = getEdgeRingGroup()
        for e in sortGrp:
            listVtx = vtxLoopOrder(e)
            firstN = listVtx[0].split('[')[1].split(']')[0]
            secN = listVtx[1].split('[')[1].split(']')[0]
            if int(firstN) > int(secN):
                listVtx.reverse()
            listVtxFGrp.append(listVtx)
            positionListA = []
            for n in listVtx:
                getPo = _point_pos(n)
                positionListA.append(getPo)
            p1 = _point_pos(listVtx[0])
            p2 = _point_pos(listVtx[-1])
            radius = math.sqrt((p1[0] - p2[0]) ** 2 + (p1[1] - p2[1]) ** 2 + (p1[2] - p2[2]) ** 2) / 2
            p3 = mc.pointPosition(listVtx[int(len(listVtx) / 2)], w=1)
            p4 = [(p2[0] + p1[0]) / 2, (p2[1] + p1[1]) / 2, (p2[2] + p1[2]) / 2]
            distanceBC = math.sqrt((p4[0] - p3[0]) ** 2 + (p4[1] - p3[1]) ** 2 + (p4[2] - p3[2]) ** 2) / 2
            if distanceBC < 0.001:
                distanceBC = 0.001
            distanceBD = radius / 2.0
            OD = (distanceBC ** 2 + distanceBD ** 2) / (2 * distanceBC)
            newR = radius + OD
            radiusBestFitGrp.append(newR)
            radiusGrp.append(radius)
            newNode = mc.createNode('makeTwoPointCircularArc')
            arcGrp.append(newNode)
            mc.setAttr(newNode + '.pt1', p1[0], p1[1], p1[2])
            mc.setAttr(newNode + '.pt2', p2[0], p2[1], p2[2])
            mc.setAttr(newNode + '.tac', 0)
            mc.setAttr(newNode + '.r', newR)
            mc.setAttr(newNode + '.d', 3)
            sectionNumber = len(e)
            mc.setAttr(newNode + '.s', sectionNumber)
            newCurve = mc.createNode('nurbsCurve')
            mc.connectAttr(newNode + '.oc', newCurve + '.cr')
            transformNode = mc.listRelatives(newCurve, fullPath=True, parent=True)
            curveName = mc.listRelatives(parent=True)
            curveGrp.append(curveName[0])
            mc.setAttr(curveName[0] + '.visibility', 0)
            cvList = []
            cvList.append(listVtx[0])
            cvList.append(listVtx[int(len(listVtx) / 2)])
            cvList.append(listVtx[-1])
            points = []
            for cv in cvList:
                x, y, z = _point_pos(cv)
                this_point = om.MPoint(x, y, z)
                points.append(this_point)
            vectors = [ points[i + 1] - points[i] for i in range(len(points) - 1) ]
            if vectors[0] == vectors[1]:
                mc.move(0.001, 0, 0, e[1:-1], r=1, cs=1, ls=1, wd=1)
                points = []
                for cv in cvList:
                    x, y, z = _point_pos(cv)
                    this_point = om.MPoint(x, y, z)
                    points.append(this_point)
                vectors = [ points[i + 1] - points[i] for i in range(len(points) - 1) ]
            Nx = vectors[0][1] * vectors[1][2] - vectors[0][2] * vectors[1][1]
            Ny = vectors[0][2] * vectors[1][0] - vectors[0][0] * vectors[1][2]
            Nz = vectors[0][0] * vectors[1][1] - vectors[0][1] * vectors[1][0]
            mc.setAttr(newNode + '.directionVectorX', Nx)
            mc.setAttr(newNode + '.directionVectorY', Ny)
            mc.setAttr(newNode + '.directionVectorZ', Nz)
            mc.group(em=True, name=curveName[0] + '_offsetSemi')
            mc.group(em=True, name=curveName[0] + '_aim')
            mc.setAttr(curveName[0] + '_offsetSemi.translateX', p1[0])
            mc.setAttr(curveName[0] + '_offsetSemi.translateY', p1[1])
            mc.setAttr(curveName[0] + '_offsetSemi.translateZ', p1[2])
            mc.setAttr(curveName[0] + '_aim.translateX', p2[0])
            mc.setAttr(curveName[0] + '_aim.translateY', p2[1])
            mc.setAttr(curveName[0] + '_aim.translateZ', p2[2])
            const = mc.aimConstraint(curveName[0] + '_aim', curveName[0] + '_offsetSemi')
            mc.delete(const, curveName[0] + '_aim')
            mc.parent(curveName[0], curveName[0] + '_offsetSemi')
            mc.FreezeTransformations()
            mc.move(p1[0], p1[1], p1[2], curveName[0] + '.scalePivot', curveName[0] + '.rotatePivot', a=1)
            totalEdgeLoopLength = 0
            sum = 0
            Llist = []
            uList = []
            pList = []
            for i in range(len(listVtx) - 1):
                pA = _point_pos(listVtx[i])
                pB = _point_pos(listVtx[i + 1])
                checkDistance = math.sqrt((pA[0] - pB[0]) ** 2 + (pA[1] - pB[1]) ** 2 + (pA[2] - pB[2]) ** 2)
                Llist.append(checkDistance)
                totalEdgeLoopLength = totalEdgeLoopLength + checkDistance
            totalLenGrp.append(totalEdgeLoopLength)
            goEven = mc.checkBox('evenCurveEdgeLength', q=1, v=1)
            if goEven == 1:
                avg = totalEdgeLoopLength / len(e)
                for j in range(len(e)):
                    sum = (j + 1) * avg
                    uList.append(sum)
            else:
                for j in Llist:
                    sum = sum + j
                    uList.append(sum)

            ulistGrp.append(uList)
            for k in uList:
                p = k / totalEdgeLoopLength * sectionNumber
                pList.append(p)

            for q in range(len(pList) - 1):
                pp = mc.pointOnCurve(curveName[0], pr=pList[q], p=1)
                _move_world(listVtx[q + 1], (pp[0], pp[1], pp[2]))
            backupCurve = mc.duplicate(curveName[0])
            p1A = _point_pos(listVtx[1])
            p2A = _point_pos(listVtx[-2])
            mid1x = (p1A[0] - p1[0]) / 2 + p1[0]
            mid1y = (p1A[1] - p1[1]) / 2 + p1[1]
            mid1z = (p1A[2] - p1[2]) / 2 + p1[2]
            mid2x = (p2A[0] - p2[0]) / 2 + p2[0]
            mid2y = (p2A[1] - p2[1]) / 2 + p2[1]
            mid2z = (p2A[2] - p2[2]) / 2 + p2[2]
            positionListA.insert(1, [mid1x, mid1y, mid1z])
            positionListA.insert(len(positionListA) - 1, [mid2x, mid2y, mid2z])
            for x in range(len(positionListA)):
                mc.move(positionListA[x][0], positionListA[x][1], positionListA[x][2], backupCurve[0] + '.cv[' + str(x) + ']', a=1)
            blendName = mc.blendShape(backupCurve[0], curveName[0], w=[(0, 1)], en=0)
            blendNodeList.append(blendName[0])
        meshName = selEdge[0].split('.')[0]
        cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
        mel.eval(cmd)
        mc.select(selEdge)
        ctx = 'unBevelCtx'
        if mc.draggerContext(ctx, exists=True):
            mc.deleteUI(ctx)
        mc.draggerContext(ctx, pressCommand=semiCirclePress, rc=semiCircleOff, dragCommand=semiCircleDrag, fnz=semiCircleFnz, name=ctx, cursor='crossHair', undoMode='step')
        mc.setToolTo(ctx)
def semiCircleFnz():
    mc.setToolTo('selectSuperContext')
    cleanList = ('makeTwoPointCircularAr*','*Semi*')
    for c in cleanList:
        _delete_if_exists(c)

def semiCircleOff():
    mc.setToolTo('selectSuperContext')
    cleanList = ('makeTwoPointCircularAr*','*Semi*')
    for c in cleanList:
        _delete_if_exists(c)
def semiCirclePress():
    global currentRotRecord
    global currentEnRecord
    global screenX
    global screenY
    currentRotRecord = 0
    currentEnRecord = 0
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, anchorPoint=True)
    screenX = vpX
    screenY = vpY
    t = radiusGrp[0] / radiusBestFitGrp[0]
    screenX = (vpX + t) / 1.9
def semiCircleDrag():
    global currentRotRecord
    global currentEnRecord
    modifiers = mc.getModifiers()
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, dragPoint=True)
    distanceA = (vpX - screenX) / 100
    t = distanceA
    fu = 1 / (1 + t ** 5 / 100)
    if modifiers == 4:
        for c in curveGrp:
            mc.setAttr(c + '.rotateX', 0)
    elif modifiers == 1:
        rotateRun = mc.getAttr(curveGrp[0] + '.rotateX')
        if currentRotRecord > vpX:
            rotateRun = rotateRun + 2
        else:
            rotateRun = rotateRun - 2
        for c in curveGrp:
            mc.setAttr(c + '.rotateX', rotateRun)
        currentRotRecord = vpX
    elif modifiers == 8:
        evRun = mc.getAttr(blendNodeList[0] + '.envelope')
        if currentEnRecord > vpX:
            evRun = evRun + 0.05
        else:
            evRun = evRun - 0.05
        if evRun > 1:
            evRun = 1
        elif evRun < 0:
            evRun = 0
        for f in blendNodeList:
            mc.setAttr(f + '.envelope', evRun)
        currentEnRecord = vpX
    else:
        for f in blendNodeList:
            mc.setAttr(f + '.envelope', 0)

        for a in range(len(arcGrp)):
            newR = radiusGrp[a] * (1 + fu * 5)
            mc.setAttr(arcGrp[a] + '.radius', newR)
    for i in range(len(arcGrp)):
        pList = []
        uList = ulistGrp[i]
        for k in uList:
            p = k / totalLenGrp[i] * sectionNumber
            pList.append(p)
        listVtx = listVtxFGrp[i]
        for q in range(len(pList) - 1):
            pp = mc.pointOnCurve(curveGrp[i], pr=pList[q], p=1)
            _move_world(listVtx[q + 1], (pp[0], pp[1], pp[2]))
    mc.refresh(f=True)

def tensionGo():
    global selEdge
    global selMeshForDeformer
    global ctx
    selEdge = mc.filterExpand(expand=True, sm=32)
    currentDropOff = 1
    snapCheck = 1
    goEven = mc.checkBox('evenCurveEdgeLength', q=1, v=1)
    conP = 2
    curveT = 1
    goArc = 1
    selMeshForDeformer = mc.ls(sl=1, o=1)
    getCircleState, listVtx = vtxLoopOrderCheck(selEdge)
    deformerNames = []
    midP = int(len(listVtx) / 2)
    mc.move(0.01, 0, 0, selEdge[midP], r=1, cs=1, ls=1, wd=1)
    p1 = _point_pos(listVtx[0])
    p2 = _point_pos(listVtx[midP])
    p3 = _point_pos(listVtx[-1])
    newNode = mc.createNode('makeThreePointCircularArc')
    mc.setAttr(newNode + '.pt1', p1[0], p1[1], p1[2])
    mc.setAttr(newNode + '.pt2', p2[0], p2[1], p2[2])
    mc.setAttr(newNode + '.pt3', p3[0], p3[1], p3[2])
    mc.setAttr(newNode + '.d', 3)
    mc.setAttr(newNode + '.s', len(listVtx))
    newCurve = mc.createNode('nurbsCurve')
    mc.connectAttr(newNode + '.oc', newCurve + '.cr')
    mc.delete(ch=1)
    transformNode = mc.listRelatives(newCurve, fullPath=True, parent=True)
    mc.rename(transformNode, 'arcCurve')
    numberP = 0
    numberP = int(conP) - 1
    mc.rebuildCurve('arcCurve', ch=1, rpo=1, rt=0, end=1, kr=0, kcp=0, kep=1, kt=0, s=numberP, d=3, tol=0.01)
    mc.delete('arcCurve', ch=1)
    totalEdgeLoopLength = 0
    sum = 0
    Llist = []
    uList = []
    pList = []
    for i in selEdge:
        e2v = mc.polyListComponentConversion(i, fe=1, tv=1)
        e2v = mc.ls(e2v, fl=1)
        pA = _point_pos(e2v[0])
        pB = _point_pos(e2v[1])
        checkDistance = math.sqrt((pA[0] - pB[0]) ** 2 + (pA[1] - pB[1]) ** 2 + (pA[2] - pB[2]) ** 2)
        Llist.append(checkDistance)
        totalEdgeLoopLength = totalEdgeLoopLength + checkDistance
    if goEven == 1:
        avg = totalEdgeLoopLength / len(selEdge)
        for j in range(len(selEdge)):
            sum = (j + 1) * avg
            uList.append(sum)
    else:
        for j in Llist:
            sum = sum + j
            uList.append(sum)
    for k in uList:
        p = k / totalEdgeLoopLength
        pList.append(p)
    for q in range(len(pList)):
        if q + 1 == len(listVtx):
            pp = mc.pointOnCurve('arcCurve', pr=0, p=1)
            _move_world(listVtx[0], (pp[0], pp[1], pp[2]))
        else:
            pp = mc.pointOnCurve('arcCurve', pr=pList[q], p=1)
            _move_world(listVtx[q + 1], (pp[0], pp[1], pp[2]))
    mc.delete('arcCurve', ch=1)
    mc.select('arcCurve')
    mc.nurbsCurveToBezier()
    try:
        deformerNames = mc.wire(selMeshForDeformer, gw=0, en=1, ce=0, li=0, w='arcCurve', uct=0)
    except Exception:
        deformerNames = mc.wire(selMeshForDeformer, gw=0, en=1, ce=0, li=0, w='arcCurve')
    mc.setAttr(deformerNames[0] + '.dropoffDistance[0]', 0.1)
    cA = _point_pos('arcCurve.cv[0]')
    cD = _point_pos('arcCurve.cv[3]')
    try:
        mc.select('arcCurve.cv[1]')
        mc.cluster(useComponentTags=0)
        checkSel = mc.ls(sl=1)
        mc.rename(checkSel[0], 'ccBHandle')
    except Exception:
        mc.cluster('arcCurve.cv[1]', name='ccB')

    mc.move(cA[0], cA[1], cA[2], 'ccBHandle.scalePivot', 'ccBHandle.rotatePivot', a=True, ws=True)
    try:
        mc.select('arcCurve.cv[2]')
        mc.cluster(useComponentTags=0)
        checkSel = mc.ls(sl=1)
        mc.rename(checkSel[0], 'ccCHandle')
    except Exception:
        mc.cluster('arcCurve.cv[2]', name='ccC')
    mc.move(cD[0], cD[1], cD[2], 'ccCHandle.scalePivot', 'ccCHandle.rotatePivot', a=True, ws=True)
    mc.setAttr('arcCurve.visibility', 0)
    mc.setAttr('ccBHandle.visibility', 0)
    mc.setAttr('ccCHandle.visibility', 0)
    meshName = selEdge[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(selEdge)
    hideList = ['arcCurve','arcCurveBaseWire','ccBHandle','ccCHandle']
    for h in hideList:
        mc.setAttr((h + '.hiddenInOutliner'), 1)
    ctx = 'tensionCtx'
    if mc.draggerContext(ctx, exists=True):
        mc.deleteUI(ctx)
    mc.draggerContext(ctx, pressCommand=tesnionPress, rc=tesnionOff, dragCommand=tesnionDrag, fnz=tesnionFnz, name=ctx, cursor='crossHair', undoMode='step')
    mc.setToolTo(ctx)
def tesnionFnz():
    mc.delete(selMeshForDeformer, ch=1)
    mc.setToolTo('selectSuperContext')
    cleanList = ('arc*','cc*Handl*')
    for c in cleanList:
        _delete_if_exists(c)
def tesnionOff():
    pass
def tesnionPress():
    global screenX
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, anchorPoint=True)
    screenX = vpX
def tesnionDrag():
    modifiers = mc.getModifiers()
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, dragPoint=True)
    distanceA = (screenX - vpX) / 100
    t = 1 + distanceA
    if modifiers == 4:
        mc.setAttr('ccBHandle.scaleX', t)
        mc.setAttr('ccBHandle.scaleY', t)
        mc.setAttr('ccBHandle.scaleZ', t)
    elif modifiers == 1:
        mc.setAttr('ccCHandle.scaleX', t)
        mc.setAttr('ccCHandle.scaleY', t)
        mc.setAttr('ccCHandle.scaleZ', t)
    elif modifiers == 8:
        mc.setAttr('ccBHandle.scaleX', 1)
        mc.setAttr('ccBHandle.scaleY', 1)
        mc.setAttr('ccBHandle.scaleZ', 1)
        mc.setAttr('ccCHandle.scaleX', 1)
        mc.setAttr('ccCHandle.scaleY', 1)
        mc.setAttr('ccCHandle.scaleZ', 1)
    else:
        mc.setAttr('ccBHandle.scaleX', t)
        mc.setAttr('ccBHandle.scaleY', t)
        mc.setAttr('ccBHandle.scaleZ', t)
        mc.setAttr('ccCHandle.scaleX', t)
        mc.setAttr('ccCHandle.scaleY', t)
        mc.setAttr('ccCHandle.scaleZ', t)
    mc.refresh(f=True)

def unBevelGo():
    checCurrentkHUD =  mc.headsUpDisplay(lh=1)
    if checCurrentkHUD is not None:
        for t in checCurrentkHUD:
            mc.headsUpDisplay(t, rem=1)
    global ppData
    global vLData
    global cLData
    global cumulative_fractions
    global storeUniBevelCountA
    global storeUniBevelCountB
    storeUniBevelCountA = 100
    storeUniBevelCountB = 100
    ppData = []
    vLData = []
    cLData = []
    cumulative_fractions = []
    selEdge = mc.filterExpand(expand=True ,sm=32)
    if not selEdge:
        mc.warning("UnBevel: select bevel edges first.")
        return
    _delete_if_exists('saveSel')
    mc.sets(name="saveSel", text= "saveSel")
    sortGrp =  unBevelgetEdgeRingGroup()
    for e in sortGrp:
        # skip groups that cannot be unbeveled (straight, closed, too short)
        try:
            pPoint,vList,cList = unBevelEdgeLoop(e)
        except Exception:
            continue
        if not vList:
            continue
        ppData.append(pPoint)
        vLData.append(vList)
        cLData.append(cList)
    mc.select(selEdge)
    if not vLData:
        _delete_if_exists('saveSel')
        mc.warning("UnBevel: nothing to unbevel - select bevel profile edges (2+ edges per chain, not straight).")
        return
    cumulative_fractions = unBevelFractions(selEdge, len(vLData))

    global ctx
    ctx = 'unBevelCtx'
    # Delete dragger context if it already exists
    if mc.draggerContext(ctx, exists=True):
        mc.deleteUI(ctx)
    # Create dragger context and set it to the active tool
    mc.draggerContext(ctx, pressCommand = unBevelPress, rc = unBevelOff, dragCommand = unBevelDrag, name=ctx, cursor='crossHair',undoMode='step')
    mc.setToolTo(ctx)


def unBevelFractions(selEdge, groupCount):
    """Falloff fraction (0..1) per bevel group, used by Shift/Ctrl drag.
    Uses the loop running along the bevel when one exists, otherwise
    falls back to an even spread by group index."""
    fallback = [0.0] if groupCount < 2 else [round(float(i) / (groupCount - 1), 3) for i in range(groupCount)]
    try:
        selEdges = mc.ls(selEdge, fl=1)
        tVer = _to_vertices(selEdges)
        tFac = _to_faces(tVer,internal=1)
        tEdg = _to_edges(tFac,internal=1)
        findLoop = list(set(tEdg) - set(selEdges))
        if not findLoop:
            return fallback
        oneLoop = mc.ls(mc.polySelectSp(findLoop[0],q=1, loop=1), fl=1)
        goodLoop = mc.ls(list(set(oneLoop) & set(tEdg)), fl=1)
        if not goodLoop:
            return fallback
        getCircleState, getVOrder = vtxLoopOrderCheck(goodLoop)
        distances = calculate_edge_distances(getVOrder)
        distances.insert(0, 0)
        total_distance = sum(distances)
        if total_distance < 1e-9:
            return fallback
        result = []
        cumulative_sum = 0
        for distance in distances:
            cumulative_sum += distance
            result.append(round(cumulative_sum / total_distance, 3))
        if len(result) < groupCount:
            return fallback
        return result
    except Exception:
        return fallback


def unBevelOff():
    if mc.headsUpDisplay('HUDunBevelStep', exists=True):
        mc.headsUpDisplay( 'HUDunBevelStep',rem=True)
    global vLData
    flattenList = []
    for v in vLData:
        for x in range(len(v)):
            flattenList.append(v[x])
    if not flattenList:
        mc.setToolTo('selectSuperContext')
        _delete_if_exists('saveSel')
        return
    mc.polyMergeVertex(flattenList, d=0.001, am=0, ch=0)
    if mc.objExists('saveSel'):
        mc.select('saveSel')
    meshName = flattenList[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName +'", "edge");'
    mel.eval(cmd)
    mc.setToolTo('selectSuperContext')
    _delete_if_exists('saveSel')
            
            
def currentStep():
    global viewPortCount
    if viewPortCount >= 1:
        getPercent = viewPortCount/100.0
    elif viewPortCount < 1 and viewPortCount >0:
        getPercent = 0.1
    elif viewPortCount == 0:
        getPercent = 0
    getNumber= '%.2f' % getPercent
    return getNumber

def unBevelPress():
    global storeUniBevelCountA
    global storeUniBevelCountB
    global ctx
    global screenX,screenY
    global lockCount
    global storeCount
    global viewPortCount
    viewPortCount = 0
    lockCount = 50
    storeCount = 0
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, anchorPoint=True)
    screenX = vpX
    screenY = vpY
    lockX = vpX
    mc.headsUpDisplay( 'HUDunBevelStep', section=1, block=0, blockSize='large', label='unBevel', labelFontSize='large', command=currentStep, atr=1)
   
   
def unBevelDrag():
    global storeUniBevelCountA
    global storeUniBevelCountB
    global storeCount
    global viewPortCount
    global ppData
    global vLData
    global screenX,screenY
    global lockCount
    global cLData
    global setCurrent
    global cumulative_fractions
    movePN = 0
    modifiers = mc.getModifiers()
    vpX, vpY, _ = mc.draggerContext(ctx, query=True, dragPoint=True)
    if(modifiers == 5):
        for i in range(len(ppData)):
            mc.scale(0,0,0, vLData[i], cs=1, r=1, p= (ppData[i][0],ppData[i][1],ppData[i][2]))
        viewPortCount = 0
    elif(modifiers == 8):
        if screenX > vpX:
            lockCount = lockCount -1
        else:
            lockCount = lockCount + 1
        screenX = vpX
        if lockCount > 0:
            getX = int(lockCount / 10)*10
            if storeCount != getX:
                storeCount = getX
                for i in range(len(ppData)):
                    for v in range(len(vLData[i])):
                        moveX = ppData[i][0] - (cLData[i][v][0]* lockCount)
                        moveY = ppData[i][1] - (cLData[i][v][1]* lockCount)
                        moveZ = ppData[i][2] - (cLData[i][v][2]* lockCount)
                        _move_world(vLData[i][v], (moveX, moveY, moveZ))
            viewPortCount = storeCount
        else:
            viewPortCount = 0.1
    else:
        if screenX > vpX:
            lockCount = lockCount -5
        else:
            lockCount = lockCount + 5
        screenX = vpX
        if lockCount > 0:
            if(modifiers == 1):
                lockCountA = lockCount
                lockCountB = storeUniBevelCountB
                for i in range(len(ppData)):
                    for v in range(len(vLData[i])):
                        moveX = ppData[i][0] - (cLData[i][v][0] * (lockCountB + ((lockCountA - lockCountB) * cumulative_fractions[i])))
                        moveY = ppData[i][1] - (cLData[i][v][1] * (lockCountB + ((lockCountA - lockCountB) * cumulative_fractions[i])))
                        moveZ = ppData[i][2] - (cLData[i][v][2] * (lockCountB + ((lockCountA - lockCountB) * cumulative_fractions[i])))
                        _move_world(vLData[i][v], (moveX, moveY, moveZ))
                storeUniBevelCountA = lockCount
            elif (modifiers == 4):
                lockCountA = storeUniBevelCountA
                lockCountB = lockCount
                for i in range(len(ppData)):
                    for v in range(len(vLData[i])):
                        moveX = ppData[i][0] - (cLData[i][v][0] * (lockCountB + ((lockCountA - lockCountB) * cumulative_fractions[i])))
                        moveY = ppData[i][1] - (cLData[i][v][1] * (lockCountB + ((lockCountA - lockCountB) * cumulative_fractions[i])))
                        moveZ = ppData[i][2] - (cLData[i][v][2] * (lockCountB + ((lockCountA - lockCountB) * cumulative_fractions[i])))
                        _move_world(vLData[i][v], (moveX, moveY, moveZ))
                storeUniBevelCountB = lockCount
            else:
                storeUniBevelCountA = lockCount
                storeUniBevelCountB = lockCount
                for i in range(len(ppData)):
                    for v in range(len(vLData[i])):
                        moveX = ppData[i][0] - (cLData[i][v][0]* lockCount)
                        moveY = ppData[i][1] - (cLData[i][v][1]* lockCount)
                        moveZ = ppData[i][2] - (cLData[i][v][2]* lockCount)
                        _move_world(vLData[i][v], (moveX, moveY, moveZ))
            viewPortCount = lockCount
        else:
            viewPortCount = 0.1
    mc.refresh(f=True)

def unBevelEdgeRing():
    selEdge = mc.filterExpand(expand=True ,sm=32)
    if selEdge:
        _delete_if_exists('saveSel')
        mc.sets(name="saveSel", text= "saveSel")
        sortGrp =  unBevelgetEdgeRingGroup()
        for e in sortGrp:
            unBevelEdgeLoop(e)    
        mc.select(selEdge)
        mc.ConvertSelectionToVertices()
        mc.polyMergeVertex(d=0.001, am=0, ch=1)
        mc.select('saveSel')
        mc.delete('saveSel')

def unBevelEdgeLoop(edgelist):
    getCircleState, listVtx = vtxLoopOrderCheck(edgelist)
    if getCircleState == 1 or len(listVtx) < 3:
        return None, [], []
    checkA = angleBetweenThreeP(listVtx[1],listVtx[0],listVtx[-1])
    angleA = math.degrees(checkA)
    checkB = angleBetweenThreeP(listVtx[-2],listVtx[-1],listVtx[0])
    angleB = math.degrees(checkB)
    angleC = 180 - angleA -angleB
    if abs(math.sin(math.radians(angleC))) < 1e-6:
        # end edges are parallel (straight chain) - no corner to rebuild
        return None, [], []
    distanceC = distanceBetween(listVtx[0],listVtx[-1])
    distanceA = distanceC / math.sin(math.radians(angleC)) * math.sin(math.radians(angleA))
    distanceB = distanceC / math.sin(math.radians(angleC)) * math.sin(math.radians(angleB))
    oldDistA = distanceBetween(listVtx[-2],listVtx[-1])
    oldDistB = distanceBetween(listVtx[0],listVtx[1])
    if oldDistB < 1e-9:
        return None, [], []
    scalarB = distanceB / oldDistB 
    pA = _point_pos(listVtx[0])
    pB = _point_pos(listVtx[1])
    newP = [0,0,0]
    newP[0] = ((pB[0]-pA[0])*scalarB) + pA[0]
    newP[1] = ((pB[1]-pA[1])*scalarB) + pA[1]
    newP[2] = ((pB[2]-pA[2])*scalarB) + pA[2]
    listVtx = listVtx[1:-1]
    storeDist = []
    for l in listVtx:
        sotreXYZ = [0,0,0]
        p=mc.xform(l,q=True,t=True,ws=True)
        sotreXYZ[0] = (newP[0] -p[0])/100
        sotreXYZ[1] = (newP[1] -p[1])/100
        sotreXYZ[2] = (newP[2] -p[2])/100
        storeDist.append(sotreXYZ)
    return newP,listVtx,storeDist

@_undo_chunk
def roundCorner90Go():
    goEven = mc.checkBox('evenRoundEdgeLength', q=1, v=1)
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    for e in sortGrp:
        check = []
        check.append(e[0])
        check.append(e[-1])
        e2v = _to_vertices(check)
        if len(e2v) != 3:
            roundCorner90(e)
            if goEven == 1:
                evenEdgeLoopLength(e)
                roundCorner90(e)
    meshName = edgeLoopSel[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)
def roundCorner90(flatList):
    cleanList = ('newCircleGuid*','tempGuid*','arcCurv*','upperLo*','aimLo*','tempCircleGuide*','baseLo*')
    for c in cleanList:
        _delete_if_exists(c)
    edgeSel = flatList
    listVtx = vtxLoopOrder(edgeSel)
    pointA = listVtx[0]
    pointB = listVtx[-1]
    xA, yA, zA = _point_pos(pointA)
    xB, yB, zB = _point_pos(pointB )
    avgX = 0
    avgY = 0
    avgZ = 0
    for i in range(1, len(listVtx)-1):
        xP, yP, zP = _point_pos(listVtx[i])
        avgX = avgX + xP
        avgY = avgY + yP
        avgZ = avgZ + zP
    xMid = avgX / (len(listVtx)-2)
    yMid = avgY / (len(listVtx)-2)
    zMid = avgZ / (len(listVtx)-2)
    distanceBetween = math.sqrt((xA - xB) * (xA - xB) + (yA - yB) * (yA - yB) + (zA - zB) * (zA - zB))
    circleR = distanceBetween / math.sqrt( 2 )
    mc.circle( nr=(0, 0 ,circleR), c=(0, 0, 0),r= circleR,n='tempCircleGuideA')
    mc.spaceLocator(n='upperLoc')
    mc.spaceLocator(n='aimLoc')
    mc.spaceLocator(n='baseLoc')
    mc.select('upperLoc','aimLoc','baseLoc')
    mc.CenterPivot()
    mc.setAttr(('upperLoc.scale'),0.01,0.01,0.01)
    mc.setAttr(('aimLoc.scale'),0.01,0.01,0.01)
    mc.setAttr(('aimLoc.translate'),0, 1,-1)
    mc.setAttr(('upperLoc.translate'),0, 1,1)
    consNode = mc.aimConstraint('aimLoc','baseLoc',offset=[0,0,0], weight=1, aimVector=[1,0,0], upVector=[0,1,0], worldUpType='object', worldUpObject='upperLoc')
    mc.setAttr(('baseLoc.translate'),xA, yA, zA)
    mc.setAttr(('aimLoc.translate'),xB, yB, zB )
    mc.setAttr(('upperLoc.translate'),xMid,yMid,zMid)
    mc.select('tempCircleGuideA','baseLoc')
    mc.matchTransform()
    mc.duplicate('tempCircleGuideA',smartTransform=1,n='newCircleGuide')
    mc.setAttr(('newCircleGuide.translate'),xB, yB, zB)
    intersectC = mc.curveIntersect('tempCircleGuideA','newCircleGuide')
    sPosX, sPosY,sPosZ = mc.pointOnCurve('tempCircleGuideA' , pr = float(intersectC[0]), p=1)
    cPosX, cPosY,cPosZ = mc.pointOnCurve('tempCircleGuideA' , pr = float(intersectC[2]), p=1)
    distA = math.sqrt((xMid - sPosX) * (xMid - sPosX) + (yMid - sPosY) * (yMid - sPosY) + (zMid - sPosZ) * (zMid - sPosZ))
    distB = math.sqrt((xMid - cPosX) * (xMid - cPosX) + (yMid - cPosY) * (yMid - cPosY) + (zMid - cPosZ) * (zMid - cPosZ))
    newCenter = []
    if distA > distB:
        newCenter = [sPosX, sPosY,sPosZ ]
    else:
        newCenter = [cPosX, cPosY,cPosZ ]
    mc.setAttr(('newCircleGuide.translate'),newCenter[0], newCenter[1], newCenter[2])
    mc.makeIdentity('newCircleGuide', apply=1, t=1,r=1,s=1)
    selectionList = om.MSelectionList()
    selectionList.add('newCircleGuide')
    dagPath = om.MDagPath()
    selectionList.getDagPath(0, dagPath)
    omCurveOut = om.MFnNurbsCurve(dagPath)
    for m in range(1,len(listVtx)) :
        xK, yK, zK = _point_pos(listVtx[m])
        pointInSpace = om.MPoint(xK,yK,zK)
        closestPoint = om.MPoint()
        closestPoint = omCurveOut.closestPoint(pointInSpace)
        _move_world(listVtx[m] , (closestPoint[0], closestPoint[1], closestPoint[2]))
    cleanList = ('newCircleGuid*','tempGuid*','arcCurv*','upperLo*','aimLo*','tempCircleGuide*','baseLo*')
    for c in cleanList:
        _delete_if_exists(c)
@_undo_chunk
def roundCorner180Go():
    goEven = mc.checkBox('evenRoundEdgeLength', q=1, v=1)
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    for e in sortGrp:
        check = []
        check.append(e[0])
        check.append(e[-1])
        e2v = _to_vertices(check)
        if len(e2v) != 3:
            roundCorner180(e)
            if goEven == 1:
                evenEdgeLoopLength(e)
                roundCorner180(e)
    meshName = edgeLoopSel[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)
def roundCorner180(flatList):
    cleanList = ('newCircleGuid*','tempGuid*','arcCurv*','upperLo*','aimLo*','tempCircleGuide*','baseLo*')
    for c in cleanList:
        _delete_if_exists(c)
    listVtx = vtxLoopOrder(flatList)
    pointA = listVtx[0]
    pointB = listVtx[-1]
    xA, yA, zA = _point_pos(pointA)
    xB, yB, zB = _point_pos(pointB )
    avgX = 0
    avgY = 0
    avgZ = 0
    for i in range(1, len(listVtx)-1):
        xP, yP, zP = _point_pos(listVtx[i])
        avgX = avgX + xP
        avgY = avgY + yP
        avgZ = avgZ + zP
    xMid = avgX / (len(listVtx)-2)
    yMid = avgY / (len(listVtx)-2)
    zMid = avgZ / (len(listVtx)-2)
    distanceBetween = math.sqrt((xA - xB) * (xA - xB) + (yA - yB) * (yA - yB) + (zA - zB) * (zA - zB))
    circleR = distanceBetween / 2
    mc.circle( nr=(0, 0 ,circleR), c=(0, 0, 0),r= circleR,n='newCircleGuide')
    mc.spaceLocator(n='upperLoc')
    mc.spaceLocator(n='aimLoc')
    mc.spaceLocator(n='baseLoc')
    mc.select('upperLoc','aimLoc','baseLoc')
    mc.CenterPivot()
    mc.setAttr(('upperLoc.scale'),0.01,0.01,0.01)
    mc.setAttr(('aimLoc.scale'),0.01,0.01,0.01)
    mc.setAttr(('aimLoc.translate'),0, 1,-1)
    mc.setAttr(('upperLoc.translate'),0, 1,1)
    consNode = mc.aimConstraint('aimLoc','baseLoc',offset=[0,0,0], weight=1, aimVector=[1,0,0], upVector=[0,1,0], worldUpType='object', worldUpObject='upperLoc')
    mc.setAttr(('baseLoc.translate'),xA, yA, zA)
    mc.setAttr(('aimLoc.translate'),xB, yB, zB )
    mc.setAttr(('upperLoc.translate'),xMid,yMid,zMid)
    mc.select('newCircleGuide','baseLoc')
    mc.matchTransform()
    xC = (xA - xB)/2 + xB
    yC = (yA - yB)/2 + yB
    zC = (zA - zB)/2 + zB
    mc.setAttr(('newCircleGuide.translate'),xC, yC, zC)
    mc.makeIdentity('newCircleGuide', apply=1, t=1,r=1,s=1)
    selectionList = om.MSelectionList()
    selectionList.add('newCircleGuide')
    dagPath = om.MDagPath()
    selectionList.getDagPath(0, dagPath)
    omCurveOut = om.MFnNurbsCurve(dagPath)
    for m in range(1,len(listVtx)) :
        xK, yK, zK = _point_pos(listVtx[m])
        pointInSpace = om.MPoint(xK,yK,zK)
        closestPoint = om.MPoint()
        closestPoint = omCurveOut.closestPoint(pointInSpace)
        _move_world(listVtx[m] , (closestPoint[0], closestPoint[1], closestPoint[2]))
    cleanList = ('newCircleGuid*','tempGuid*','arcCurv*','upperLo*','aimLo*','tempCircleGuide*','baseLo*')
    for c in cleanList:
        _delete_if_exists(c)
@_undo_chunk
def roundCorner360Go():
    checkEven = mc.checkBox('evenRoundEdgeLength', q=1,v=1)
    pivotSnapSwitch = mc.checkBox('evenRoundPivotSnap', q=1,v=1)
    getFaceList = mc.filterExpand(ex=1, sm=34)
    if getFaceList:
        mc.ConvertSelectionToEdgePerimeter()
    edgeLoopSel = mc.ls(sl=1,fl=1)
    mc.polyCircularizeEdge(constructionHistory=0, alignment=0, radialOffset=0, normalOffset=0, normalOrientation=0, smoothingAngle=30, evenlyDistribute = checkEven, divisions=0, supportingEdges=0, twist=0, relaxInterior=1)
    sortGrp = getEdgeRingGroup()
    meshName = edgeLoopSel[0].split('.')[0]
    mc.delete(meshName,ch =1)
    if pivotSnapSwitch == 1:
        if len(sortGrp) > 1:
            alignCircleShape()
def alignCircleShape():
    pivotSnapTypeCheck = mc.radioButtonGrp('PivotSnapType', q=1,sl=1)
    cleanList = ('baseCircleCurv*','tempCenterCurve*','xxxx','tempCircleCenterLin*','upperLo*','aimLo*','baseLo*')
    for c in cleanList:
        _delete_if_exists(c)
    baseLoopNumber = 0
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    curveList = []
    targetLoop = ''
    vCheck = float('inf')
    if pivotSnapTypeCheck == 2:
        vCheck = 0
    for e in sortGrp:
        bbox =mc.xform(e, q=1, ws=1, bb=1)
        xSide = (bbox[3]-bbox[0])*(bbox[3]-bbox[0])
        ySide = (bbox[5]-bbox[2])*(bbox[5]-bbox[2])
        zSide = (bbox[4]-bbox[1])*(bbox[4]-bbox[1])
        bboxV =  xSide+ySide+zSide
        if pivotSnapTypeCheck == 1:
            if bboxV < vCheck:
                vCheck = bboxV
                targetLoop = e
        else:
            if bboxV > vCheck:
                vCheck = bboxV
                targetLoop = e
    mc.select(targetLoop)
    cirvleNode = mc.polyToCurve(ch=0,form=2, degree=1, conformToSmoothMeshPreview=1,n='baseCircleCurve')
    mc.CenterPivot()
    mc.select(targetLoop)
    mc.ConvertSelectionToVertices()
    edgeSel = mc.ls(sl=1,fl=1)
    baseLoopNumber = len(edgeSel)
    pointA = edgeSel[0]
    pointB = edgeSel[-1]
    pointC = edgeSel[int(len(edgeSel)/2)]
    xA, yA, zA = _point_pos(pointA)
    xB, yB, zB = _point_pos(pointB )
    xC, yC, zC = _point_pos(pointC )
    mc.spaceLocator(n='upperLoc')
    mc.spaceLocator(n='aimLoc')
    mc.spaceLocator(n='baseLoc')
    mc.select('upperLoc','aimLoc','baseLoc')
    mc.CenterPivot()
    mc.setAttr(('upperLoc.scale'),0.01,0.01,0.01)
    mc.setAttr(('aimLoc.scale'),0.01,0.01,0.01)
    mc.setAttr(('aimLoc.translate'),0, 1,-1)
    mc.setAttr(('upperLoc.translate'),0, 1,1)
    consNode = mc.aimConstraint('aimLoc','baseLoc',offset=[0,0,0], weight=1, aimVector=[1,0,0], upVector=[0,1,0], worldUpType='object', worldUpObject='upperLoc')
    mc.setAttr(('baseLoc.translate'),xA, yA, zA)
    mc.setAttr(('aimLoc.translate'),xB, yB, zB )
    mc.setAttr(('upperLoc.translate'),xC, yC, zC)
    mc.curve(d=1, p=[(0,0,0),(0,0,-10000)], k=[0,1],name = 'tempCircleCenterLine')
    mc.CenterPivot()
    mc.select('tempCircleCenterLine','baseLoc')
    mc.matchTransform(rot=1)
    mc.select('tempCircleCenterLine','baseCircleCurve')
    mc.matchTransform(pos=1)
    mc.makeIdentity('tempCircleCenterLine', apply=1, t=1,r=1,s=1)
    selectionList = om.MSelectionList()
    selectionList.add('tempCircleCenterLine')
    dagPath = om.MDagPath()
    selectionList.getDagPath(0, dagPath)
    omCurveOut = om.MFnNurbsCurve(dagPath)
    matchList =  list(set(edgeLoopSel)-set(targetLoop))
    mc.select(matchList)
    sortGrp = getEdgeRingGroup()
    mc.spaceLocator(n='xxxx')
    meshName = edgeLoopSel[0].split('.')[0]
    for e in sortGrp:
        mc.select(e)
        cirvleNode = mc.polyToCurve(ch=0,form=2, degree=1, conformToSmoothMeshPreview=1,name='tempCenterCurve01')
        mc.CenterPivot()
        mc.select('baseCircleCurve',cirvleNode[0])
        mc.matchTransform()
        mc.makeIdentity('baseCircleCurve', apply=1, t=1,r=1,s=1)
        baseLength = mc.arclen( 'baseCircleCurve' )
        targetLength = mc.arclen( cirvleNode[0] )
        scaleV = targetLength / baseLength
        mc.setAttr(('baseCircleCurve.scale'),scaleV,scaleV,scaleV)
        compareCVList = mc.ls(('baseCircleCurve.cv[*]'),fl=1)
        bboxPiv =mc.xform('baseCircleCurve', q=1, ws=1, piv=1)
        pointInSpace = om.MPoint(bboxPiv[0],bboxPiv[1],bboxPiv[2])
        closestPoint = om.MPoint()
        closestPoint = omCurveOut.closestPoint(pointInSpace)
        _move_world('xxxx', (closestPoint[0], closestPoint[1], closestPoint[2]))
        mc.select('baseCircleCurve','xxxx')
        mc.matchTransform(pos=1)
        mc.select(e)
        mc.ConvertSelectionToVertices()
        listVtx = mc.ls(sl=1,fl=1)
        mc.setToolTo('moveSuperContext')
        centerP = mc.manipMoveContext("Move", q=1,p=1)
        nodeCluster = mc.cluster(n= 'centerGrp')
        pointInSpace = om.MPoint(centerP[0],centerP[1],centerP[2])
        closestPoint = om.MPoint()
        closestPoint = omCurveOut.closestPoint(pointInSpace)
        _move_world_rpr(nodeCluster[1], (closestPoint[0], closestPoint[1], closestPoint[2]))
        mc.delete(meshName,ch =1)
        if baseLoopNumber == len(listVtx):
            for m in listVtx :
                xK, yK, zK = _point_pos(m)
                checkDist = float('inf')
                getCV = []
                toRemove = ''
                for c in compareCVList:
                    xN, yN, zN = _point_pos(c)
                    dist = math.sqrt((xK - xN) * (xK - xN) + (yK - yN) * (yK - yN) + (zK - zN) * (zK - zN))
                    if dist < checkDist:
                        checkDist = dist
                        getCV = [xN,yN,zN]
                        toRemove = c
                _move_world(m , ( getCV[0], getCV[1], getCV[2]))
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)
    cleanList = ('baseCircleCurv*','tempCenterCurve*','xxxx','tempCircleCenterLin*','upperLo*','aimLo*','baseLo*')
    for c in cleanList:
        _delete_if_exists(c)
@_undo_chunk
def strigtenEdgeLoopGo():
    goEven = mc.checkBox('evenCurveEdgeLength', q=1, v=1)
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    for e in sortGrp:
        strigtenEdgeLoop(e)
        if goEven == 1:
            evenEdgeLoopLength(e)
    meshName = edgeLoopSel[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)
def strigtenEdgeLoop(flatList):
    _delete_if_exists('tempCenterLin*')
    edgeSel = flatList
    listVtx = vtxLoopOrder(edgeSel)
    xA, yA, zA = _point_pos(listVtx[0])
    xB, yB, zB = _point_pos(listVtx[-1])
    mc.curve(d=1, p=[(xA, yA, zA),(xB, yB, zB)], k=[0,1],name = 'tempCenterLine')
    selectionList = om.MSelectionList()
    selectionList.add('tempCenterLine')
    dagPath = om.MDagPath()
    selectionList.getDagPath(0, dagPath)
    omCurveOut = om.MFnNurbsCurve(dagPath)
    for m in listVtx :
        xK, yK, zK = _point_pos(m)
        pointInSpace = om.MPoint(xK,yK,zK)
        closestPoint = om.MPoint()
        closestPoint = omCurveOut.closestPoint(pointInSpace)
        _move_world(m, ( closestPoint[0], closestPoint[1], closestPoint[2]))
    _delete_if_exists('tempCenterLin*')
@_undo_chunk
def evenEdgeLoopGo():
    edgeLoopSel = mc.ls(sl=1,fl=1)
    sortGrp = getEdgeRingGroup()
    for e in sortGrp:
        check = []
        check.append(e[0])
        check.append(e[-1])
        e2v = _to_vertices(check)
        if len(e2v) != 3:
            evenEdgeLoopLength(e)
    meshName = edgeLoopSel[0].split('.')[0]
    cmd = 'doMenuNURBComponentSelection("' + meshName + '", "edge");'
    mel.eval(cmd)
    mc.select(edgeLoopSel)
def vtxLoopOrder(edgelist):
    """Return ordered vertex list for an edge loop/chain.
    Delegates to vtxLoopOrderCheck, discarding the circle-state flag.
    Now also handles closed loops correctly (previously returned []).
    """
    if edgelist:
        _circleState, result = vtxLoopOrderCheck(edgelist)
        return result
    return []
def getEdgeRingGroupList(selEdges):
    if selEdges:
        trans = selEdges[0].split(".")[0]
        e2vInfos = mc.polyInfo(selEdges, ev=True)
        e2vDict = {}
        fEdges = []
        for info in e2vInfos:
            evList = _polyinfo_int_list(info)
            e2vDict.update(dict([(evList[0], evList[1:])]))
        while True:
            try:
                startEdge, startVtxs = e2vDict.popitem()
            except Exception:
                break
            edgesGrp = [startEdge]
            num = 0
            for vtx in startVtxs:
                curVtx = vtx
                while True:

                    nextEdges = []
                    for k in e2vDict:
                        if curVtx in e2vDict[k]:
                            nextEdges.append(k)
                    if nextEdges:
                        if len(nextEdges) == 1:
                            if num == 0:
                                edgesGrp.append(nextEdges[0])
                            else:
                                edgesGrp.insert(0, nextEdges[0])
                            nextVtxs = e2vDict[nextEdges[0]]
                            curVtx = [ vtx for vtx in nextVtxs if vtx != curVtx ][0]
                            e2vDict.pop(nextEdges[0])
                        else:
                            break
                    else:
                        break
                num += 1
            fEdges.append(edgesGrp)
        retEdges =[]
        for f in fEdges:
            collectList=[]
            for x in f:
                getCom= (trans +".e["+ str(x) +"]")
                collectList.append(getCom)
            retEdges.append(collectList)
        return retEdges

def vtxLoopOrderCheck(selEdges):
    shapeNode = mc.listRelatives(selEdges[0], fullPath=True , parent=True )
    transformNode = mc.listRelatives(shapeNode[0], fullPath=True , parent=True )
    edgeNumberList = []
    for a in selEdges:
        checkNumber = ((a.split('.')[1]).split('\n')[0]).split(' ')
        for c in checkNumber:
            findNumber = ''.join([n for n in c.split('|')[-1] if n.isdigit()])
            if findNumber:
                edgeNumberList.append(findNumber)
    getNumber = []
    for s in selEdges:
        getNumber.extend(_polyinfo_first_numbers(s, ev=True))
    dup = set([x for x in getNumber if getNumber.count(x) > 1])
    getHeadTail = list(set(getNumber) - dup)
    checkCircleState = 0
    if not getHeadTail: #close curve
        checkCircleState = 1
        getHeadTail.append(getNumber[0])
    vftOrder = []
    vftOrder.append(getHeadTail[0])
    count = 0
    while len(dup)> 0 and count < 1000:
        checkVtx = transformNode[0]+'.vtx['+ vftOrder[-1] + ']'
        getNumber = _polyinfo_first_numbers(checkVtx, ve=True)
        findNextEdge = []
        for g in getNumber:
            if g in edgeNumberList:
                findNextEdge = g
        edgeNumberList.remove(findNextEdge)
        checkVtx = transformNode[0]+'.e['+ findNextEdge + ']'
        getNumber = _polyinfo_first_numbers(checkVtx, ev=True)
        gotNextVtx = []
        for g in getNumber:
            if g in dup:
                gotNextVtx = g
        if gotNextVtx:
            dup.remove(gotNextVtx)
            vftOrder.append(gotNextVtx)
        count +=  1
    if checkCircleState == 0:
        vftOrder.append(getHeadTail[1])
    else:#close curve remove connected vtx
        if vftOrder[0] == vftOrder[1]:
            vftOrder = vftOrder[1:]
        elif vftOrder[0] == vftOrder[-1]:
            vftOrder = vftOrder[0:-1]
    finalList = []
    for v in vftOrder:
        finalList.append(transformNode[0]+'.vtx['+ v + ']' )

    return checkCircleState, finalList

def distanceBetween(p1, p2):
    pA = _point_pos(p1)
    pB = _point_pos(p2)
    dist = math.sqrt((pA[0] - pB[0]) ** 2 + (pA[1] - pB[1]) ** 2 + (pA[2] - pB[2]) ** 2)
    return dist
def angleBetweenThreeP(pA, pB, pC):
    a = _point_pos(pA)
    b = _point_pos(pB)
    c = _point_pos(pC)
    ba = [ aa - bb for aa, bb in zip(a, b) ]
    bc = [ cc - bb for cc, bb in zip(c, b) ]
    nba = math.sqrt(sum((x ** 2.0 for x in ba)))
    ba = [ x / nba for x in ba ]
    nbc = math.sqrt(sum((x ** 2.0 for x in bc)))
    bc = [ x / nbc for x in bc ]
    scalar = sum((aa * bb for aa, bb in zip(ba, bc)))
    angle = math.acos(scalar)
    return angle


def getEdgeRingGroup():
    selEdges = mc.ls(sl=1, fl=1)
    trans = selEdges[0].split('.')[0]
    e2vInfos = mc.polyInfo(selEdges, ev=True)
    e2vDict = {}
    fEdges = []
    for info in e2vInfos:
        evList = _polyinfo_int_list(info)
        e2vDict.update(dict([(evList[0], evList[1:])]))
    while True:
        try:
            startEdge, startVtxs = e2vDict.popitem()
        except Exception:
            break
        edgesGrp = [startEdge]
        num = 0
        for vtx in startVtxs:
            curVtx = vtx
            while True:
                nextEdges = []
                for k in e2vDict:
                    if curVtx in e2vDict[k]:
                        nextEdges.append(k)

                if nextEdges:
                    if len(nextEdges) == 1:
                        if num == 0:
                            edgesGrp.append(nextEdges[0])
                        else:
                            edgesGrp.insert(0, nextEdges[0])
                        nextVtxs = e2vDict[nextEdges[0]]
                        curVtx = [ vtx for vtx in nextVtxs if vtx != curVtx ][0]
                        e2vDict.pop(nextEdges[0])
                    else:
                        break
                else:
                    break
            num += 1
        fEdges.append(edgesGrp)
    retEdges = []
    for f in fEdges:
        collectList = []
        for x in f:
            getCom = trans + '.e[' + str(x) + ']'
            collectList.append(getCom)
        retEdges.append(collectList)
    return retEdges

def unBevelgetEdgeRingGroup():
    selEdges = mc.ls(sl=1,fl=1)
    tVer = _to_vertices(selEdges)
    tFac = _to_faces(tVer,internal=1)
    tEdg = _to_edges(tFac,internal=1)
    findLoop = list(set(tEdg) - set(selEdges))
    if findLoop:
        oneLoop = mc.ls(mc.polySelectSp(findLoop[0],q=1, loop=1), fl=1)
        getCircleState, getVOrder = vtxLoopOrderCheck(oneLoop)
        trans = selEdges[0].split(".")[0]
        e2vInfos = mc.polyInfo(selEdges, ev=True)
        e2vDict = {}
        fEdges = []
        for info in e2vInfos:
            evList = _polyinfo_int_list(info)
            e2vDict.update(dict([(evList[0], evList[1:])]))
        while True:
            try:
                startEdge, startVtxs = e2vDict.popitem()
            except Exception:
                break
            edgesGrp = [startEdge]
            num = 0
            for vtx in startVtxs:
                curVtx = vtx
                while True:
                    
                    nextEdges = []
                    for k in e2vDict:
                        if curVtx in e2vDict[k]:
                            nextEdges.append(k)
                    if nextEdges:
                        if len(nextEdges) == 1:
                            if num == 0:
                                edgesGrp.append(nextEdges[0])
                            else:
                                edgesGrp.insert(0, nextEdges[0])
                            nextVtxs = e2vDict[nextEdges[0]]
                            curVtx = [ vtx for vtx in nextVtxs if vtx != curVtx ][0]
                            e2vDict.pop(nextEdges[0])
                        else:
                            break
                    else:
                        break
                num += 1
            fEdges.append(edgesGrp)
        retEdges =[]
        for f in fEdges:
            collectList=[]
            for x in f:
                getCom= (trans +".e["+ str(x) +"]")
                collectList.append(getCom)
            retEdges.append(collectList)
        newOrderList = []    
        for g in getVOrder:
            for e in retEdges:
                tVV = mc.ls(mc.polyListComponentConversion(e, tv=True), fl=True,l=1)
                if g in tVV:
                    newOrderList.append(e)
        return newOrderList
    else:
        # single profile chain (or chains with no enclosed faces):
        # treat each connected chain of 2+ edges as one bevel group
        groups = getEdgeRingGroupList(selEdges) or []
        return [g for g in groups if len(g) >= 2]
        

def jwLoopEdgePlus(angle):
    currentSelp = mc.ls(sl=True, fl=True)
    mc.polySelectConstraint(m=2, w=1, pp=4, m3a=angle, t=0x8000)
    wholeLoop = mc.ls(sl=True, fl=True)
    mc.polySelectConstraint(m=2, w=2, t=0x8000)
    removeInnerEdges = mc.ls(sl=True, fl=True)
    if len(wholeLoop) != len(removeInnerEdges):
        mc.select(wholeLoop)
        mc.select(removeInnerEdges, d=True)
    mc.polySelectConstraint(m=0, w=0)
    mc.polySelectConstraint(disable=True)
    
def convertSel2Border():
    mc.ConvertSelectionToEdges()
    mc.polySelectConstraint(m=2, t=0x8000, w=1)
    mc.polySelectConstraint(disable=True)

def edgeSlide():
    mc.polySlideEdgeCtx("polySlideEdgeContext", e=True, useSnapping=False)
    mc.setToolTo("polySlideEdgeContext")


def smartLP(PM):
    selEdge = mc.ls(sl=True, fl=True)
    mc.polySelectConstraint(disable=True)
    if PM == "minus":
        if len(selEdge) > 1:
            mc.polySelectConstraint(pp=6, t=0x8000)
            mc.polySelectConstraint(m=0, w=0) 
            mc.polySelectConstraint(disable=True) 
    else:
        mc.polySelectConstraint(m=2, w=2, t=0x8000)
        selInner = mc.ls(sl=True, fl=True)
        mc.select(selEdge, r=True)
        mc.polySelectConstraint(m=2, w=1, t=0x8000)
        selBorder = mc.ls(sl=True, fl=True)
        mc.select(selEdge, r=True)
        if len(selInner) > len(selBorder):
            mc.polySelectConstraint(pp=5, t=0x8000)
            mc.polySelectConstraint(m=0, w=0)
            mc.polySelectConstraint(disable=True)
        else:
            mc.polySelectConstraint(pp=1, m=2, w=1, t=0x8000)
            mc.polySelectConstraint(m=0, w=0)
            mc.polySelectConstraint(disable=True)


def growRingSel():
    firstSel = mc.ls(sl=True, fl=True)
    cmd = 'polySelectEdgesEveryN "edgeRing" 1';
    mel.eval(cmd)
    growAll = mc.ls(sl=True, fl=True)
    newFace = mc.polyListComponentConversion(firstSel, fe=True, tf=True)
    newEdges = _to_edges(newFace, ff=True)
    commonItems = list(set(newEdges) & set(growAll))
    mc.select(commonItems)

def shrinkRingSel():
    firstSel = mc.ls(sl=True, fl=True)
    newVert = mc.polyListComponentConversion(firstSel, fe=True, tv=True)
    mc.select(newVert)
    mc.ConvertSelectionToContainedFaces(newVert)
    mc.ConvertSelectionToEdgePerimeter()
    newBorder = mc.ls(sl=True, fl=True)
    diffItems = list(set(firstSel) - set(newBorder))
    mc.select(diffItems)


@_undo_chunk
def ringSpray():
    edges = mc.ls(fl=True, sl=True)
    mc.polySelectConstraint(m=2, w=2, type=0x8000)
    mc.polySelectConstraint(disable=True)
    getPoints = mc.ls( mc.polyListComponentConversion(edges, tv=True),fl=True)
    edgeLoopExt = mc.ls( mc.polySelectSp(edges, q=1, loop=1),fl=True)
    for p in getPoints:
        surEedge = mc.ls( mc.polyListComponentConversion(p, te=True),fl=True)
        nextTwoEdge = list(set(surEedge) - set(edgeLoopExt))
        surPoints = mc.ls( mc.polyListComponentConversion(nextTwoEdge, tv=True),fl=True)
        surPoints.remove(p) 
        if len(surPoints) == 2:
            ptA = mc.xform(surPoints[0], q=True, t=True, ws=True)
            ptB = mc.xform(surPoints[1], q=True, t=True, ws=True)
            midP = mc.xform(p, q=True, t=True, ws=True)
            distA = math.sqrt( ((ptA[0] - midP[0])**2)  + ((ptA[1] - midP[1])**2) + ((ptA[2] - midP[2])**2))
            distB = math.sqrt( ((ptB[0] - midP[0])**2)  + ((ptB[1] - midP[1])**2) + ((ptB[2] - midP[2])**2))
            scaleBaseP = ''
            scaleDistP = 0
            if distA > distB:
                scaleBaseP = ptA
                scaleDistP = distA
            else:
                 scaleBaseP = ptB
                 scaleDistP = distB
            avgDist = ( distA + distB )/2
            magV =  avgDist /scaleDistP
            if magV < 1: 
                vectBtwPnts= ((scaleBaseP[0] -midP[0])*-1), ((scaleBaseP[1] -midP[1])*-1), ((scaleBaseP[2] -midP[2])*-1)
                vectorToFinish = om.MFloatVector(vectBtwPnts[0],vectBtwPnts[1],vectBtwPnts[2])
                raySource = om.MFloatPoint(scaleBaseP[0],scaleBaseP[1],scaleBaseP[2])
                rayDirection = vectorToFinish
                magnitude = vectorToFinish.length()
                new_magnitude = magnitude * magV
                direction_normalized = vectorToFinish.normal()
                scaled_direction = direction_normalized * new_magnitude
                new_endpoint = raySource + scaled_direction
                mc.move(new_endpoint.x, new_endpoint.y, new_endpoint.z, p , absolute=True)

@_undo_chunk
def loopTargetCollapse():
    target = mc.intField("collapseLoopNumber", q=1,v = 1)
    checkEdges = mc.ls(selection=True, flatten=True)
    checkNumberA = getEdgeRingGroupList(checkEdges)
    if len(checkNumberA) == 1:
        mc.select(checkEdges, r=True)
        if mc.objExists("edgeGepLock"):
            mc.delete("edgeGepLock*")
        mc.sets(name="edgeGepLock", text="edgeGepLock")
        cvListFlat = mc.ls(mc.polyListComponentConversion(fromEdge=True, toVertex=True),fl=1)
        count = 0
        if len(cvListFlat) == len(checkEdges):
            while len(checkEdges) > target and count < 100:
                mc.select("edgeGepLock", r=True)
                jwShortEdge('min')
                mc.polyCollapseEdge()
                mc.select("edgeGepLock", r=True)
                checkEdges = mc.ls(selection=True, flatten=True)
                count += 1
        else:
            mc.select(checkEdges)
            smartLP('minus')
            checkEdges = mc.ls(selection=True, flatten=True)
            if mc.objExists("edgeGepLock"):
                mc.delete("edgeGepLock*")
            mc.sets(name="edgeGepLock", text="edgeGepLock")
            mc.select("edgeGepLock", r=True)
            while len(checkEdges) > (target - 2) and count < 100:
                mc.select("edgeGepLock", r=True)
                jwShortEdge('min')
                mc.polyCollapseEdge()
                mc.select("edgeGepLock", r=True)
                checkEdges = mc.ls(selection=True, flatten=True)
                count += 1
            mc.select("edgeGepLock", r=True)
            smartLP('plus')
        evenEdgeLoopGo()
        if mc.objExists("edgeGepLock"):
            mc.delete("edgeGepLock*")
@_undo_chunk
def jwSmartVert2EdgeGo():
    sels = mc.ls(sl=True, o=True) or mc.ls(hl=True)
    if sels:
        mc.delete(sels, ch=True)
    selEdges = mc.filterExpand(ex=True, sm=32) or []
    selCV = mc.filterExpand(ex=True, sm=31) or []
    if len(selCV) > 0 and len(selEdges) == 0:
        mc.ConvertSelectionToEdges()
        #mc.GrowPolygonSelectionRegion()
        unwantEdge = mc.ls(sl=True, fl=True)
        mc.select(selCV)
        mc.ConvertSelectionToFaces()
        mc.polySelectConstraint(mode=2, type=0x0008, size=3)
        mc.polySelectConstraint(disable=True)
        mc.ConvertSelectionToEdges()
        mc.select(unwantEdge, d=True)
        getMaxEdge() 
        mc.select(selCV, add=True)
    elif len(selCV) > 0 and len(selEdges) == 1:
        vertexToEdgeMulti()
    elif len(selCV) == 1 and len(selEdges) == 2:
        verticesA = mc.ls(mc.polyListComponentConversion(selEdges[0], toVertex=True),fl=1)
        verticesB = mc.ls(mc.polyListComponentConversion(selEdges[1], toVertex=True),fl=1)
        common_items = list(set(verticesA) & set(verticesB))
        mc.select(common_items,selCV)
        mc.polyConnectComponents(ch=0, insertWithEdgeFlow=0, adjustEdgeFlow=0)

def getMaxEdge():
    value = 0
    edges = mc.filterExpand(ex=True, sm=32)
    target_edge = ''
    for edge in edges:
        vertices = mc.ls(mc.polyListComponentConversion(edge, toVertex=True),fl=1)
        v1 = _point_pos(vertices[0])
        v2 = _point_pos(vertices[1])
        check_edge_length = math.sqrt((v1[0] - v2[0])**2 + (v1[1] - v2[1])**2 + (v1[2] - v2[2])**2)
        if check_edge_length > value:
            value = check_edge_length
            target_edge = edge
    mc.select(target_edge)


def vertexToEdgeMulti():
    cleanList = ('KeepEdge','KeepCV','NewCV')
    for c in cleanList:
        _delete_if_exists(c)
    sel = mc.ls(sl=1, fl=1)
    mc.select(cl=1)
    Verts = []
    Edge = []
    newVertAddList = []
    for s in sel:
        if '.vtx[' in s:
            Verts.append(s)
        elif '.e[' in s:
            Edge.append(s)
    if len(Edge) == 1 and len(Verts) > 0:
        mc.sets(name='KeepEdge', text='g')
        mc.sets(Edge, add='KeepEdge')
        mc.sets(name='KeepCV', text='g')
        mc.sets(Verts, add='KeepCV')
        mc.sets(name='NewCV', text='g')
        for v in Verts:
            getEdge = mc.ls(mc.sets('KeepEdge', query=True),fl=1)
            for g in getEdge:
                EdgeNumber = int(g.split('[')[-1].split(']')[0])
                vertList = _to_vertices(g)
                vertPA = mc.xform(vertList[0], q=True, ws=True, translation=True)
                vertPB = mc.xform(vertList[1], q=True, ws=True, translation=True)
                vertPC = mc.xform(v, q=True, ws=True, translation=True)
                VA = om.MVector(vertPA[0],vertPA[1],vertPA[2])
                VB = om.MVector(vertPB[0],vertPB[1],vertPB[2])
                VC = om.MVector(vertPC[0],vertPC[1],vertPC[2])
                VAB = VB - VA
                magnitude = VAB.length()
                if magnitude != 0:
                    DA = om.MVector(VAB.x / magnitude, VAB.y / magnitude, VAB.z / magnitude)
                else:
                    DA = om.MVector(VAB)
                t = (VC - VA) * DA
                closest_point = VA + DA * t
                wPos = [closest_point.x, closest_point.y, closest_point.z]
                if wPos != vertPA and wPos != vertPB:
                    AC = closest_point - VA
                    BC = closest_point - VB
                    if AC * BC < 0:
                        mc.polySplit(g, ip=[(EdgeNumber, 0.5)], ch=0)
                        lastVert = str(v.split('.')[0]) + '.vtx[' + str(mc.polyEvaluate(v, v=1)) + ']'
                        mc.xform(lastVert, ws=True, t=(closest_point.x, closest_point.y, closest_point.z))
                        mc.polyConnectComponents([v, lastVert], ch=0)
                        mc.sets(lastVert, add='NewCV')
                else:
                    checkExistEdge = _to_edges(v)
                    if wPos == vertPA:
                        checkCurrentEdge = _to_edges(vertList[0])
                        common_elements = [element for element in checkExistEdge if element in checkCurrentEdge]
                        if len(common_elements) == 0:
                            mc.polyConnectComponents([v, vertList[0]], ch=0)
                    else:
                        checkCurrentEdge = _to_edges(vertList[1])
                        common_elements = [element for element in checkExistEdge if element in checkCurrentEdge]
                        if len(common_elements) == 0:
                            mc.polyConnectComponents([v, vertList[1]], ch=0)
        getNewCV = mc.ls(mc.sets('NewCV', query=True),fl=1)
        if getNewCV:
            mc.select('NewCV')
        else:
            mc.select(Verts,Edge)
        for c in cleanList:
            _delete_if_exists(c)
        jwSmartVert2EdgeGo()
                           
def get_vertex_position(vertex_name):
    sel_list = oma.MSelectionList()
    sel_list.add(vertex_name)
    dag_path, component = sel_list.getComponent(0)
    vtx_iter = oma.MItMeshVertex(dag_path, component)
    position = vtx_iter.position(oma.MSpace.kWorld)
    return position

def calculate_edge_distances(vertex_list):
    distances = []
    for i in range(len(vertex_list) - 1):
        vtx1 = get_vertex_position(vertex_list[i])
        vtx2 = get_vertex_position(vertex_list[i + 1])
        distance = (vtx2 - vtx1).length()
        distances.append(distance)
    return distances



# ------------------------------------------------------------
# basic vector helpers
# ------------------------------------------------------------

def vec_add(a, b):
    return (a[0] + b[0], a[1] + b[1], a[2] + b[2])


def vec_sub(a, b):
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def vec_mul(a, s):
    return (a[0] * s, a[1] * s, a[2] * s)


def vec_div(a, s):
    if abs(s) < 1e-12:
        return (0.0, 0.0, 0.0)
    return (a[0] / s, a[1] / s, a[2] / s)


def dot(a, b):
    return a[0]*b[0] + a[1]*b[1] + a[2]*b[2]


def cross(a, b):
    return (
        a[1]*b[2] - a[2]*b[1],
        a[2]*b[0] - a[0]*b[2],
        a[0]*b[1] - a[1]*b[0]
    )


def length(v):
    return math.sqrt(dot(v, v))


def normalize(v):
    l = length(v)
    if l < 1e-12:
        return (0.0, 0.0, 0.0)
    return (v[0] / l, v[1] / l, v[2] / l)


def distance_pos(a, b):
    return length(vec_sub(b, a))


def angle_between(a, b):
    la = length(a)
    lb = length(b)
    if la < 1e-12 or lb < 1e-12:
        return 0.0
    c = dot(a, b) / (la * lb)
    c = max(-1.0, min(1.0, c))
    return math.acos(c)


# ------------------------------------------------------------
# geometric helpers
# ------------------------------------------------------------

def ari_point_normal_point(a, nm, p):
    d = -a[0]*nm[0] - a[1]*nm[1] - a[2]*nm[2]
    lmn = nm[0]*nm[0] + nm[1]*nm[1] + nm[2]*nm[2]
    if abs(lmn) < 1e-12:
        return p

    x1 = (p[0]*(nm[1]*nm[1] + nm[2]*nm[2]) - (p[1]*nm[1] + p[2]*nm[2] + d)*nm[0]) / lmn
    y1 = (p[1]*(nm[2]*nm[2] + nm[0]*nm[0]) - (p[2]*nm[2] + p[0]*nm[0] + d)*nm[1]) / lmn
    z1 = (p[2]*(nm[0]*nm[0] + nm[1]*nm[1]) - (p[0]*nm[0] + p[1]*nm[1] + d)*nm[2]) / lmn
    return (x1, y1, z1)


def rot_position(pos, rot_rad, mode):
    if mode == 0:  # X
        return (
            pos[0],
            pos[1] * math.cos(rot_rad) - pos[2] * math.sin(rot_rad),
            pos[1] * math.sin(rot_rad) + pos[2] * math.cos(rot_rad)
        )
    elif mode == 1:  # Y
        return (
            pos[2] * math.sin(rot_rad) + pos[0] * math.cos(rot_rad),
            pos[1],
            pos[2] * math.cos(rot_rad) - pos[0] * math.sin(rot_rad)
        )
    else:  # Z
        return (
            pos[0] * math.cos(rot_rad) - pos[1] * math.sin(rot_rad),
            pos[0] * math.sin(rot_rad) + pos[1] * math.cos(rot_rad),
            pos[2]
        )


def quaternion_multiplication(q, r):
    t1 = q[0]
    v1 = (q[1], q[2], q[3])
    t2 = r[0]
    v2 = (r[1], r[2], r[3])

    t = t1 * t2 - dot(v1, v2)
    v = vec_add(vec_add(vec_mul(v2, t1), vec_mul(v1, t2)), cross(v1, v2))
    return [t, v[0], v[1], v[2]]


def quaternion_rotate(p, v, rad):
    v = normalize(v)
    if length(v) < 1e-12:
        return p

    P = [0.0, p[0], p[1], p[2]]
    Q = [math.cos(rad / 2.0), v[0] * math.sin(rad / 2.0), v[1] * math.sin(rad / 2.0), v[2] * math.sin(rad / 2.0)]
    R = [math.cos(rad / 2.0), -v[0] * math.sin(rad / 2.0), -v[1] * math.sin(rad / 2.0), -v[2] * math.sin(rad / 2.0)]

    pqr = quaternion_multiplication(R, P)
    pqr = quaternion_multiplication(pqr, Q)
    return (pqr[1], pqr[2], pqr[3])


def quaternion_rotate_array(p_list, v, rad):
    return [quaternion_rotate(p, v, rad) for p in p_list]


def vector_average(vector_list):
    if not vector_list:
        return (0.0, 0.0, 0.0)
    total = (0.0, 0.0, 0.0)
    for v in vector_list:
        total = vec_add(total, v)
    return vec_div(total, float(len(vector_list)))


def vector_max_min_ave(vector_list):
    if not vector_list:
        return (0.0, 0.0, 0.0)

    xs = [v[0] for v in vector_list]
    ys = [v[1] for v in vector_list]
    zs = [v[2] for v in vector_list]
    return (
        (min(xs) + max(xs)) / 2.0,
        (min(ys) + max(ys)) / 2.0,
        (min(zs) + max(zs)) / 2.0
    )


def ari_equal_distance(a1, a2, par):
    direction = vec_sub(a2, a1)
    return vec_add(a1, vec_mul(direction, par))


# ------------------------------------------------------------
# component / topology helpers
# ------------------------------------------------------------

def point_position(vtx):
    pos = _point_pos(vtx)
    return (pos[0], pos[1], pos[2])


def move_vertex_world(vtx, pos):
    mc.xform(vtx, ws=True, t=(pos[0], pos[1], pos[2]))


def get_edge_vertices(edge):
    verts = mc.polyListComponentConversion(edge, tv=True)
    verts = mc.filterExpand(verts, sm=31) or []
    return verts


def get_array_piece(ver_list, start, piece, left_true):
    result = []
    for ii in range(piece):
        num = start + ii if left_true else start - ii
        if 0 <= num < len(ver_list):
            result.append(ver_list[num])
    return result


def ari_get_edge_list(get_list_edges, ver_mode):
    get_list_vertex = []
    for edge in get_list_edges:
        edge_to_vtx = mc.polyListComponentConversion(edge, tv=True)
        edge_to_vtx = mc.filterExpand(edge_to_vtx, sm=31) or []
        get_list_vertex.extend(edge_to_vtx)

    sort_edge_list = []
    sort_vertex_list = []

    for i in range(len(get_list_edges)):
        if get_list_edges[i] in sort_edge_list:
            continue

        loop_true = False

        for k in range(2):
            now_edge = get_list_edges[i]
            now_vertex = get_list_vertex[i * 2 + k]

            work_edge_list = []
            work_vertex_list = []

            if now_vertex not in sort_vertex_list:
                work_vertex_list.append(now_vertex)
                before_vertex = now_vertex

                n = 0
                while n < 100000:
                    found = False

                    for j in range(len(get_list_edges)):
                        if get_list_edges[j] == now_edge:
                            continue
                        if get_list_edges[j] in work_edge_list:
                            continue
                        if get_list_edges[j] in sort_edge_list:
                            continue

                        ver_num2 = j * 2
                        v0 = get_list_vertex[ver_num2]
                        v1 = get_list_vertex[ver_num2 + 1]

                        if now_vertex == v0:
                            now_edge = get_list_edges[j]
                            now_vertex = v1
                            if now_vertex not in work_vertex_list:
                                work_edge_list.append(now_edge)
                                work_vertex_list.append(now_vertex)
                            else:
                                loop_true = True
                            found = True
                            break

                        if now_vertex == v1:
                            now_edge = get_list_edges[j]
                            now_vertex = v0
                            if now_vertex not in work_vertex_list:
                                work_edge_list.append(now_edge)
                                work_vertex_list.append(now_vertex)
                            else:
                                loop_true = True
                            found = True
                            break

                    if before_vertex == now_vertex or not found:
                        break

                    before_vertex = now_vertex
                    n += 1

            plus_edge_work = list(work_edge_list)
            plus_vertex_work = list(work_vertex_list)

            if k == 0:
                plus_edge_work.reverse()
                plus_vertex_work.reverse()

            sort_edge_list.extend(plus_edge_work)
            sort_vertex_list.extend(plus_vertex_work)

            if k == 0:
                if plus_edge_work and plus_edge_work[0] != get_list_edges[i]:
                    sort_edge_list.append(get_list_edges[i])
                elif not plus_edge_work:
                    sort_edge_list.append(get_list_edges[i])
                else:
                    loop_true = True
            else:
                sepa = "--Loop" if loop_true else "--"
                sort_edge_list.append(sepa)
                sort_vertex_list.append(sepa)

    return sort_vertex_list if ver_mode else sort_edge_list


# ------------------------------------------------------------
# core alignment
# ------------------------------------------------------------

def ari_alignment_semicircle(ver_list_num, input_angle=0.0, move_true=True,
                             circle_true=True, angle_true=False,
                             regular_true=False, plant_true=True):
    if len(ver_list_num) <= 2:
        return 0.0

    ver_list_pos = [point_position(v) for v in ver_list_num]

    target_first_pos = ver_list_pos[0]
    target_end_pos = ver_list_pos[-1]
    target_vector = vec_sub(target_end_pos, target_first_pos)

    center_pos = vector_max_min_ave(ver_list_pos)

    vector_list = []
    triangle_normal = []

    for i in range(len(ver_list_pos)):
        vec1 = vec_sub(ver_list_pos[i], center_pos)
        vector_list.append(vec1)

        if i + 1 < len(ver_list_pos):
            vec2 = vec_sub(ver_list_pos[i + 1], center_pos)
        else:
            vec2 = vec_sub(ver_list_pos[0], center_pos)

        tri_n = cross(vec1, vec2)
        tri_n = normalize(tri_n)
        triangle_normal.append(tri_n)

    center_normal = vector_average(triangle_normal)
    center_normal = normalize(center_normal)

    if not angle_true:
        angle_total_rad = 0.0
        for i in range(1, len(ver_list_pos) - 1):
            a = vec_sub(ver_list_pos[i], target_first_pos)
            b = vec_sub(ver_list_pos[i], target_end_pos)
            angle_total_rad += angle_between(a, b)

        angle_ave_rad = angle_total_rad / float(len(ver_list_pos) - 2)
        angle_ave_deg = math.degrees(angle_ave_rad)
        input_angle = 360.0 - (angle_ave_deg * 2.0)

    rad_angle = math.radians((360.0 - input_angle) / 2.0)
    first_end_dist = distance_pos(target_first_pos, target_end_pos)

    if abs(math.sin(rad_angle)) < 1e-12:
        distance = 1.0
    else:
        distance = (first_end_dist / 2.0) / math.sin(rad_angle)

    if not move_true:
        return input_angle

    if -0.001 < input_angle < 0.001:
        for ii, vtx in enumerate(ver_list_num):
            per = float(ii) / float(len(ver_list_num) - 1)
            move_pos = ari_equal_distance(target_first_pos, target_end_pos, per)
            move_vertex_world(vtx, move_pos)
        return distance

    move_pos_list = []
    ver_total = len(ver_list_num)

    # regular_true intentionally not used here because user asked no uniform
    if not regular_true:
        for i in range(len(ver_list_num)):
            vec_pos = point_position(ver_list_num[i])
            move_pos = vec_pos

            cross_normal = cross(target_vector, center_normal)
            vertical_normal = cross(target_vector, cross_normal)

            if length(vertical_normal) < 1e-12:
                move_pos_list.append(move_pos)
                continue

            if plant_true:
                move_pos = ari_point_normal_point(target_first_pos, vertical_normal, move_pos)

            if circle_true:
                target_mid = vec_div(vec_add(target_first_pos, target_end_pos), 2.0)
                cross_normal_norm = normalize(cross_normal)

                circle_center = vec_add(
                    vec_mul(cross_normal_norm, -distance * math.cos(math.radians(input_angle / 2.0))),
                    target_mid
                )

                plane_pos_norm = normalize(vec_sub(move_pos, circle_center))
                move_pos = vec_add(vec_mul(plane_pos_norm, distance), circle_center)

            move_pos_list.append(move_pos)

    for i, vtx in enumerate(ver_list_num):
        move_vertex_world(vtx, move_pos_list[i])

    return distance


def quickEdgeSmooth_group_go(ver_list, power=10):
    angle = 0.0
    move_true = True
    circle_true = True
    angle_true = False
    plant_true = True
    regular_true = False   # no uniform
    pieces = power

    ver_size = len(ver_list)
    loop_size = ver_size - pieces

    if loop_size < 0:
        loop_size = 0
        pieces = ver_size

    ii = 0
    while ii <= loop_size:
        piece_list = get_array_piece(ver_list, ii, pieces, True)
        ari_alignment_semicircle(
            piece_list,
            input_angle=angle,
            move_true=move_true,
            circle_true=circle_true,
            angle_true=angle_true,
            regular_true=regular_true,
            plant_true=plant_true
        )
        ii += 1

        if ii > loop_size:
            break

        piece_list = get_array_piece(ver_list, loop_size + 1 - ii, pieces, True)
        ari_alignment_semicircle(
            piece_list,
            input_angle=angle,
            move_true=move_true,
            circle_true=circle_true,
            angle_true=angle_true,
            regular_true=regular_true,
            plant_true=plant_true
        )
        ii += 1


# ------------------------------------------------------------
# main
# ------------------------------------------------------------

def quickEdgeSmooth(power=10, repeat=1):
    """
    Run edge smooth on current selected edges.
    - power=10
    - repeat=1
    - no UI
    - no uniform
    """
    select_list = mc.ls(sl=True, fl=True) or []
    edges = mc.filterExpand(select_list, sm=32) or []

    if not edges:
        om.MGlobal.displayWarning("Please select edges.")
        return

    sort_ver_list = ari_get_edge_list(edges, 1)

    loop_true = False
    success_total = 0
    loop_total = 0

    for _ in range(repeat):
        ver_list_num = []
        success_counter = 0
        loop_counter = 0

        for ver in sort_ver_list:
            if ver == "--":
                if ver_list_num:
                    quickEdgeSmooth_group_go(ver_list_num, power=power)
                    success_counter += 1
                ver_list_num = []
                continue

            if ver == "--Loop":
                ver_list_num = []
                loop_true = True
                loop_counter += 1
                continue

            ver_list_num.append(ver)

        if success_counter:
            success_total = success_counter
        if loop_counter:
            loop_total = loop_counter

    msg = "Success: {} groups".format(success_total)
    if loop_true:
        msg += " | Closed edge groups skipped: {}".format(loop_total)

    print(msg)
    om.MGlobal.displayInfo(msg)

def _get_component_positions_world(components):
    if not components:
        return []
    verts = mc.polyListComponentConversion(components, toVertex=True)
    verts = mc.ls(verts, fl=True) or []
    if not verts:
        return []
    sel = oma.MSelectionList()
    for v in verts:
        sel.add(v)
    out = []
    it = oma.MItSelectionList(sel, oma.MFn.kMeshVertComponent)
    while not it.isDone():
        dag, comp = it.getComponent()
        itv = oma.MItMeshVertex(dag, comp)
        while not itv.isDone():
            out.append(itv.position(oma.MSpace.kWorld))
            itv.next()
        it.next()
    return out


def _avg_displacement(pos_a, pos_b):
    if not pos_a or not pos_b or len(pos_a) != len(pos_b):
        return 1e18, 1e18, 0.0
    total = 0.0
    minSave = 1e18
    maxSave = 0.0
    for a, b in zip(pos_a, pos_b):
        dist = (b - a).length()
        total += dist
        if dist < minSave:
            minSave = dist
        if dist > maxSave:
            maxSave = dist
    avgMove = total / float(len(pos_a))
    return avgMove, minSave, maxSave


def _mesh_fn_for(component):
    sel = oma.MSelectionList()
    sel.add(component.split('.')[0])
    return oma.MFnMesh(sel.getDagPath(0))


def _try_slide_and_measure(edges, ed=0.5, d=0):
    """Test-slide edges, measure displacement, then restore the mesh.
    Runs with undo disabled so it never touches the user's undo queue."""
    if not edges:
        return 1e18, 0.0, 1e18, False
    before = _get_component_positions_world(edges)
    fn = _mesh_fn_for(edges[0])
    saved = fn.getPoints(oma.MSpace.kObject)
    nodes = None
    avgMove, minSave, maxSave = 1e18, 1e18, 0.0
    mc.undoInfo(stateWithoutFlush=False)
    try:
        nodes = mc.polySlideEdge(edges, ed=ed, d=d)
        after = _get_component_positions_world(edges)
        avgMove, minSave, maxSave = _avg_displacement(before, after)
    except Exception:
        pass
    finally:
        try:
            # history on: deleting the slide node restores the mesh
            if nodes and mc.objExists(nodes[0]) and mc.nodeType(nodes[0]) == 'polySlideEdge':
                mc.delete(nodes[0])
            else:
                # history off: write the original points back
                fn = _mesh_fn_for(edges[0])
                fn.setPoints(saved, oma.MSpace.kObject)
                fn.updateSurface()
        except Exception:
            pass
        mc.undoInfo(stateWithoutFlush=True)
        mc.select(edges, r=True)
    return avgMove, maxSave, minSave, (avgMove < 1e17)


def auto_slide_pick_smaller(ed=0.5, prefer_if_equal=0, verbose=True):
    edges = mc.filterExpand(mc.ls(sl=True, fl=True) or [], sm=32, ex=True) or []
    if not edges:
        if verbose:
            mc.warning("Offset: select edges first.")
        return None

    move0, max0, min0, ok0 = _try_slide_and_measure(edges, ed=ed, d=0)
    move1, max1, min1, ok1 = _try_slide_and_measure(edges, ed=ed, d=1)
    if not (ok0 or ok1):
        if verbose:
            mc.warning("Offset: polySlideEdge failed in both directions (needs edge loops, not rings?).")
        return None

    if ok0 and ok1:
        chosen = prefer_if_equal if abs(move0 - move1) <= 1e-9 else (0 if move0 < move1 else 1)
        denA = min0 + max1
        denB = min1 + max0
        guessA = min0 / denA if denA > 1e-12 else 0.0
        guessB = min1 / denB if denB > 1e-12 else 0.0
        offset = min(guessA, guessB) * 1.5
    else:
        chosen = 0 if ok0 else 1
        offset = 0.0

    mc.undoInfo(openChunk=True)
    try:
        mc.polySlideEdge(edges, ed=ed, d=chosen)
        if offset > 0.0:
            mc.polySlideEdge(edges, a=1, ed=offset, d=1 - chosen)
        mc.select(edges, r=True)
    finally:
        mc.undoInfo(closeChunk=True)
    return chosen


def offsetSlide():
    auto_slide_pick_smaller(ed=0.99)
    mc.setToolTo("polySlideEdgeContext")
    mc.polySlideEdgeCtx("polySlideEdgeContext", e=True, a=1)
 
def EdgeSensei():
    fColor = (0.23,0.2,0.2)
    if mc.window("EdgeSenseiWindow", exists=True):
        mc.deleteUI("EdgeSenseiWindow", window=True)
    if mc.dockControl("EdgeSenseiDock", exists=True):
        mc.deleteUI("EdgeSenseiDock", control=True)
    edge_window = mc.window("EdgeSenseiWindow", title="EdgeSensei v1.66", widthHeight=(320, 1300),s = 1 ,mxb = False, mnb = False)
    mc.columnLayout(adj=True)
    mc.frameLayout(label="Quick Tools", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=11, cw=[(1, 50), (2, 20), (3, 50), (4, 7), (5, 50), (6, 7), (7, 50), (8, 7), (9, 65), (10, 7), (11, 65)])
    mc.text(l=" Quick")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Split",rpt=1, bgc=(0.18, 0.18, 0.18), c="mc.SplitPolygonTool()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Insert",rpt=1, bgc=(0.18, 0.18, 0.18), c="mc.SplitEdgeRingTool()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Slide",rpt=1, bgc=(0.18, 0.18, 0.18), c="edgeSlide()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Offset",rpt=1, bgc=(0.18, 0.18, 0.18), c="offsetSlide()")
    mc.setParent("..")
    mc.rowColumnLayout(nc=9, cw=[(1, 50), (2, 20), (3, 65), (4, 7), (5, 75), (6, 7), (7, 80), (8, 7), (9, 65)])
    mc.text(l="")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Connect 90",rpt=1, bgc=(0.18, 0.18, 0.18), c="jwSmartVert2EdgeGo()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Connect P2P",rpt=1, bgc=(0.18, 0.18, 0.18), c="instConnect()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Sharp Corner",rpt=1, bgc=(0.18, 0.18, 0.18), c="sharpCornerGo()")
    mc.setParent("..")
    mc.separator(height=5, style="in")
    mc.rowColumnLayout(nc=13, cw=[(1, 50), (2, 20), (3, 50), (4, 7), (5, 70), (6, 7), (7, 50), (8, 20), (9, 50), (10, 5), (11, 20), (12, 5), (13, 20)])
    mc.text(l=" Select")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Border",rpt=1, bgc=(0.18, 0.18, 0.18), c="convertSel2Border()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Contiguous",rpt=1, bgc=(0.18, 0.18, 0.18), c="jwLoopEdgePlus(30)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Shortest",rpt=1, bgc=(0.18, 0.18, 0.18), c="edgeLoopSmartSelect()")
    mc.setParent("..")
    mc.rowColumnLayout(nc=13, cw=[(1, 50), (2, 20), (3, 40), (4, 5), (5, 20), (6, 5), (7, 20), (8, 20), (9, 50), (10, 5), (11, 20), (12, 5), (13, 20)])
    mc.text(l=" ")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Loop",rpt=1, bgc=(0.18, 0.18, 0.18), c="mc.SelectEdgeLoopSp()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="+", rpt=1, bgc=(0.08, 0.18, 0.38), c='smartLP("plus")')
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="-", rpt=1, bgc=(0.08, 0.38, 0.28), c='smartLP("minus")')
    mc.text(l=" |")
    mc.iconTextButton(style="textOnly", label="Ring",rpt=1, bgc=(0.18, 0.18, 0.18), c="mc.SelectEdgeRingSp()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="+", rpt=1, bgc=(0.08, 0.18, 0.38), c='growRingSel()')
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="-", rpt=1, bgc=(0.08, 0.38, 0.28), c='shrinkRingSel()')
    mc.setParent("..")
    mc.rowColumnLayout(nc=7, cw=[(1, 50), (2, 20), (3, 50), (4, 20), (5, 50), (6, 20), (7, 50)])
    mc.setParent("..")
    mc.separator(height=5, style="in")
    mc.rowColumnLayout(nc=13, cw=[(1, 50), (2, 20), (3, 45), (4, 7), (5, 45), (6, 7), (7, 45), (8, 7), (9, 45), (10, 7), (11, 45), (12, 7), (13, 45)])
    mc.text(l="Average")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Arc", rpt=1, bgc=(0.18, 0.18, 0.18), c="quickEdgeSmooth()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Smooth", rpt=1, bgc=(0.18, 0.18, 0.18), c="edgeLoopFastSmoothGo()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Even", rpt=1, bgc=(0.18, 0.18, 0.18), c="evenEdgeLoopGo()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Spread",rpt=1, bgc=(0.18, 0.18, 0.18), c="ringSpray()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Flow",rpt=1, bgc=(0.18, 0.18, 0.18), c="mc.PolyEditEdgeFlow()")
    mc.text(l="",h=2)
    mc.setParent("..")
    mc.frameLayout(label="Arc", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=9, cw=[(1, 50), (2, 20), (3, 50), (4, 5), (5, 50), (6, 5), (7, 50), (8, 5), (9, 50)])
    mc.text(l="      3D")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="1", rpt=1, bgc=(0.18, 0.18, 0.18), c="edgeLoopPointSmoothGo(1)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="2", rpt=1, bgc=(0.18, 0.18, 0.18), c="edgeLoopPointSmoothGo(2)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="3", rpt=1, bgc=(0.18, 0.18, 0.18), c="edgeLoopPointSmoothGo(3)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="--", rpt=1, bgc=(0.18, 0.18, 0.18), c="edgeLoopPointSmoothGo(0)")
    mc.setParent("..")
    mc.rowColumnLayout(nc=9, cw=[(1, 50), (2, 20), (3, 50), (4, 5), (5, 50), (6, 5), (7, 50), (8, 5), (9, 50)])
    mc.text(l="      2D")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="1", rpt=1, bgc=(0.22, 0.22, 0.18), c="smoothEdgeLoopFromCamGo(1)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="2", rpt=1, bgc=(0.22, 0.22, 0.18), c="smoothEdgeLoopFromCamGo(2)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="3", rpt=1, bgc=(0.22, 0.22, 0.18), c="smoothEdgeLoopFromCamGo(3)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="--", rpt=1, bgc=(0.22, 0.22, 0.18), c="smoothEdgeLoopFromCamGo(0)")
    mc.text(l="", h=5)
    mc.setParent("..")
    mc.rowColumnLayout(nc=9, cw=[(1, 50), (2, 20), (3, 50), (4, 5), (5, 50), (6, 5), (7, 50), (8, 5), (9, 50)])
    mc.text(l="      Edit")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Inflate", rpt=1, bgc=(0.18, 0.18, 0.18), c="inflateGo()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Tension", rpt=1, bgc=(0.18, 0.18, 0.18), c="tensionGo()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="UnBevel", rpt=1, bgc=(0.18, 0.18, 0.18), c="unBevelGo()")
    mc.text(l="")
    mc.checkBox("evenCurveEdgeLength", label="Even", value=0)
    mc.text(l="",h=2)
    mc.setParent("..")
    mc.setParent("..")
    mc.frameLayout(label="Constant", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=7, cw=[(1, 50), (2, 20), (3, 50), (4, 7), (5, 50), (6, 17), (7, 90)])
    mc.text(l="  Extend")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="L", rpt=1,bgc=(0.08, 0.18, 0.38), c="edgeCurlRun('L',100)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="R", rpt=1,bgc=(0.08, 0.38, 0.28), c="edgeCurlRun('R',100)")
    mc.text(l="")
    mc.checkBox("lockCurveEdgeLength", label="Keep Length", value=0)
    mc.setParent("..")
    mc.rowColumnLayout(nc=7, cw=[(1, 50), (2, 20), (3, 50), (4, 7), (5, 50), (6, 20), (7, 50)])
    mc.text(l="     Curl")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="L", rpt=1,bgc=(0.08, 0.18, 0.38), c="edgeCurlRun('L',4)")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="R", rpt=1,bgc=(0.08, 0.38, 0.28), c="edgeCurlRun('R',4)")
    mc.setParent("..")
    mc.text(l="",h=2)
    mc.setParent("..")
    mc.setParent("..")
    mc.frameLayout(label="Round", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=9, cw=[(1, 50), (2, 20), (3, 50), (4, 5), (5, 50), (6, 5), (7, 50), (8, 5), (9, 50)])
    mc.text(l="")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="90", bgc=(0.18, 0.18, 0.18), c="roundCorner90Go()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="180", bgc=(0.18, 0.18, 0.18), c="roundCorner180Go()")
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="360", bgc=(0.18, 0.18, 0.18), c="roundCorner360Go()")
    mc.text(l="")
    mc.checkBox("evenRoundEdgeLength", label="Even", value=1)
    mc.setParent("..")
    mc.rowColumnLayout(nc=4, cw=[(1, 50), (2, 20), (3,110), (4,130)])
    mc.text(l="")
    mc.text(l="")
    mc.checkBox("evenRoundPivotSnap", label="Pivot Snap Type", value=0, cc='togglePST()')
    mc.radioButtonGrp("PivotSnapType", en=0, nrb=2, sl=1, la2=("Small", "Big"), cw=[(1,50), (2, 60)] )
    mc.setParent("..")
    mc.setParent("..")
    mc.frameLayout(label="Insert by Number", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.floatSliderGrp("multiInsertNo", v=2, pre=0, min=2, max=50, fmn=2, fmx=100, cw3=[50, 35, 0], label="Number  ", field=True)
    mc.rowColumnLayout(nc=5, cw=[(1, 50),(2, 20), (3, 30),(4, 9), (5, 150)])
    mc.text(l="Repeat")
    mc.text(l="")
    mc.checkBox("keepSpliteNumber", l="", v=0)
    mc.text(l="")
    mc.iconTextButton(style="textOnly", label="Split", rpt=1, bgc=(0.18, 0.18, 0.18), c="InsertMultiEdgeLoop()")
    mc.text(l="",h=2)
    mc.setParent("..")
    mc.text(l="",h=1)
    mc.setParent("..")
    mc.frameLayout(label="Insert by Length:",  bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=7, cw=[(1, 45), (2, 7), (3, 40), (4, 7),(5, 95), (6, 5),(7, 95)])
    mc.text(label="Length:")
    mc.text(l="", h=3)
    mc.floatField("refInsertLength", v = 10, pre=3)
    mc.text(l="", h=3)
    mc.button(bgc=[0.2, 0.2, 0.2], label="Check", h=23, c='measureLength("IbL")')
    mc.text(l="", h=3)
    mc.button(bgc=[0.2, 0.2, 0.2], label="Split", h=23, c="iBLGo()")
    mc.setParent('..')
    mc.text(l="",h=1)
    mc.setParent('..')
    mc.frameLayout(label="Edge Lock", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=3, cw=[(1, 50), (2, 50), (3, 175)])
    mc.text(l="   Type")
    mc.text(l="", h=3)
    mc.radioButtonGrp("lockEdgeType", nrb=2, sl=1, la2=["Absolute", "Relative"], cw=[(1, 90), (2, 70)])
    mc.setParent("..")
    mc.floatSliderGrp("lockEdgeSlider", v=0.95, min=0.001, max=0.999, s=0.01, cw3=[50, 40, 0], label="Ratio   ", field=True, dc="jwLockEvenEdgeSetNewWeight()")
    mc.rowColumnLayout(nc=7, cw=[(1, 45), (2, 7), (3, 40), (4, 7),(5, 95), (6, 5),(7, 95)])
    mc.text(l="Length")
    mc.text(l="", h=3)
    mc.floatField("lastLockEdgelength",  v = 0.02, pre=3)
    mc.text(l="", h=3)
    mc.iconTextButton(style="textOnly",label="Ratio", rpt=1, bgc=(0.18, 0.18, 0.18),c="jwLockEdgeByRatioRun()")
    mc.text(l="", h=3)
    mc.iconTextButton(style="textOnly",label="Length", rpt=1,bgc=(0.18, 0.18, 0.18),c="jwLockEdgeByLengthRun()")
    mc.text(l="",h=2)
    mc.setParent("..")
    mc.setParent("..")
    mc.text(l="",h=4)
    mc.setParent("..")
    mc.frameLayout(label="Ring Equalizer", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=11, cw=[(1, 45), (2, 7), (3, 40), (4, 7),(5, 40), (6, 30),(7, 35), (8, 3),(9, 35), (10, 3),(11, 35)])
    mc.text(l="Length")
    mc.text(l="",h=2)
    mc.floatField("equalizerLength", v=1 ,pre =3 )
    mc.text(l="",h=2)
    mc.iconTextButton(style="textOnly", label="check", bgc=(0.18, 0.18, 0.18), c='measureLength("RE")')
    mc.text(l="  |  ",h=2)
    mc.iconTextButton(style="textOnly", label="A", bgc=(0.08, 0.18, 0.38), c="ringEqualizer('A')")
    mc.text(l="",h=2)
    mc.iconTextButton(style="textOnly", label="Mid", bgc=(0.18, 0.18, 0.18), c="ringEqualizer('M')")
    mc.text(l="",h=2)
    mc.iconTextButton(style="textOnly", label="B", bgc=(0.08, 0.38, 0.28), c="ringEqualizer('B')")
    mc.setParent("..")
    mc.text(l="",h=1)
    mc.setParent('..')
    mc.frameLayout(label="Collapse Loop to Number:",  bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.text(l="",h=2)
    mc.rowColumnLayout(nc=7, cw=[(1, 45), (2, 7), (3, 40), (4, 7),(5, 95), (6, 5),(7, 95)])
    mc.text(label="Target:")
    mc.text(l="", h=3)
    mc.intField("collapseLoopNumber", v = 10)
    mc.text(l="", h=3)
    mc.button(bgc=[0.2, 0.2, 0.2], label="Collapse", h=23, c="loopTargetCollapse()")
    mc.setParent('..')
    mc.text(l="",h=1)
    mc.setParent('..')
    mc.frameLayout(label="Arc Deformer", bv=0, w=298, cll=1, cl=0 ,bgc = fColor)
    mc.frameLayout(labelVisible= False)
    mc.rowColumnLayout(nc=4 ,cw=[(1,5),(2,60),(3,20),(4,180)])
    mc.text(l ='')
    mc.text(l ='Curve Type')
    mc.text(l ='')
    mc.radioButtonGrp('curveType', nrb=2, sl=1, labelArray2=['Bezier', 'Nurbs'], cw = [(1,100),(2,100)],cc='controlNumberSwitch()')
    mc.setParent( '..' )
    mc.rowColumnLayout(nc=10 ,cw=[(1,10),(2,60),(3,10),(4,45),(5,10),(6,45),(7,10),(8,45),(9,10),(10,95)])
    mc.text(l ='')
    mc.text(l ='Options')
    mc.text(l ='')
    mc.checkBox('makeArc', label= "Arc" ,v = 1, cc ='makeArcSwitch()')
    mc.text(l ='')
    mc.checkBox('snapCurve', label= "Snap" ,v = 1, cc = 'disableEvenSpaceCheckBox()')
    mc.text(l ='')
    mc.checkBox('evenSpace', label= "Even" ,v = 1)
    mc.text(l ='')
    mc.checkBox('cleanCurve', label= "Keep Curve" ,v = 1)
    mc.setParent( '..' )
    mc.intSliderGrp('CPSlider', cw3=[80, 30, 180], label = 'Control Point ',  field= 1, min= 2, max= 10, fmx = 500, v = 3 )
    mc.separator(height= 10, style= 'in')
    mc.floatSliderGrp('dropOffSlider', h=25 , label = 'DropOff',en= 0, v = 0.01, cw3=[50, 45, 180], field=1 ,pre = 2, min= 0.01, max= 10)
    mc.floatSliderGrp('pSliderA' , h=17,label = 'front', en= 0, v = 0, cw3=[50, 45, 180], field=1 ,pre = 2, min= 0, max= 1,cc = 'loopSlideUpdate()',dc='loopSlideUpdate()')
    mc.floatSliderGrp('pSliderMid' , h=17, label = 'weight', en= 0, v = 1, cw3=[50, 45, 180], field=1 ,pre = 2, min= 0, max= 1,cc = 'loopSlideMidUpdate()',dc='loopSlideMidUpdate()')
    mc.floatSliderGrp('pSliderB' , h=17, label = 'back', en= 0, v = 1, cw3=[50, 45, 180], field=1 ,pre = 2, min= 0, max= 1,cc = 'loopSlideUpdate()',dc='loopSlideUpdate()')
    mc.rowColumnLayout(nc=4 ,cw=[(1,120),(2,80),(3,10),(4,80)])
    mc.text(l ='')
    mc.button('arcEdgeRunB', l= 'Run',  c= 'arcEdgeLoop()')
    mc.text(l ='')
    mc.button('arcEdgeDoneB', en=0, l= 'Done',  c= 'arcDone()')
    mc.text(l ='')
    mc.text(l ='')
    mc.setParent( '..' )
    mc.text(l="",h=2)
    mc.showWindow(edge_window)
    mc.window("EdgeSenseiWindow", e=1, widthHeight=(340, 1200))
    #allowedAreas = ['right', 'left']
    #mc.dockControl("EdgeSenseiDock", area="left", content = edge_window, width=360, allowedArea = allowedAreas,fl=1, label="EdgeSensei v1.0")
EdgeSensei()