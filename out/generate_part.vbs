' Assumptions: standard thickness, hole pattern, and no additional features
Set swApp = CreateObject("SldWorks.Application")
swApp.Visible = True
swApp.GetUserPreferenceStringValue(1)

' Create a new metric part
Part = swApp.NewPart()

' Sketch on the Front Plane
swApp.SketchManager.InsertSketch True
swApp.SketchManager.CreateCircleByRadius 0, 0, 42.5 ' Outer radius
swApp.SketchManager.CreateCircleByRadius 0, 0, 27.5 ' Bore radius
swApp.SketchManager.CreateCircleByRadius 0, 0, 32.5 ' Bolt circle radius

' Extrude the base
Part.FeatureExtrusion2 True, False, False, 0, 7, 0, 0

' Create holes
For i = 0 To 7
    swApp.SketchManager.InsertSketch True
    swApp.SketchManager.CreateCircleByRadius 0, 0, 48.5 ' Position for bolt hole
    swApp.FeatureCut4 False, True, False, 0, 4, 0, True
Next

MsgBox "Part created successfully!"