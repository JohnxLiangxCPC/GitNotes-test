"""Single-target simulator host, using Xcode's standard app signing and sandbox."""
from pathlib import Path
import plistlib

objects = {}
def add(isa, **fields):
    key = f"{len(objects)+1:024X}"
    objects[key] = dict(isa=isa, **fields)
    return key

def config(**settings):
    c = add("XCBuildConfiguration", name="Release", buildSettings=settings)
    return add("XCConfigurationList", buildConfigurations=[c], defaultConfigurationName="Release",
               defaultConfigurationIsVisible="0")

source = add("PBXFileReference", path="main.m", lastKnownFileType="sourcecode.c.objc", sourceTree="<group>")
product = add("PBXFileReference", path="Probe.app", explicitFileType="wrapper.application",
              sourceTree="BUILT_PRODUCTS_DIR", includeInIndex="0")
products = add("PBXGroup", name="Products", children=[product], sourceTree="<group>")
group = add("PBXGroup", children=[source, products], sourceTree="<group>")
sources = add("PBXSourcesBuildPhase", files=[add("PBXBuildFile", fileRef=source)],
              buildActionMask="2147483647", runOnlyForDeploymentPostprocessing="0")
options = config(PRODUCT_NAME="Probe", PRODUCT_BUNDLE_IDENTIFIER="invalid.fixture.credentialprobe",
                 GENERATE_INFOPLIST_FILE="YES", INFOPLIST_KEY_UILaunchScreen_Generation="YES",
                 TARGETED_DEVICE_FAMILY="1,2", CURRENT_PROJECT_VERSION="1", MARKETING_VERSION="1.0",
                 OTHER_LDFLAGS=["$(PROBE_LIBRARY)", "-framework", "UIKit", "-framework", "Foundation",
                                "-framework", "CoreFoundation", "-framework", "Security", "-liconv", "-lresolv"],
                 CODE_SIGN_STYLE="Automatic", CLANG_ENABLE_MODULES="YES", CLANG_ENABLE_OBJC_ARC="YES")
target = add("PBXNativeTarget", name="Probe", productName="Probe", buildConfigurationList=options,
             buildPhases=[sources], buildRules=[], dependencies=[], productReference=product,
             productType="com.apple.product-type.application")
project = add("PBXProject", buildConfigurationList=config(SDKROOT="iphoneos", IPHONEOS_DEPLOYMENT_TARGET="15.4"),
              compatibilityVersion="Xcode 14.0", mainGroup=group, productRefGroup=products, projectDirPath="",
              projectRoot="", targets=[target], developmentRegion="en", knownRegions=["en"])
folder = Path("Probe.xcodeproj")
folder.mkdir(exist_ok=True)
(folder / "project.pbxproj").write_bytes(plistlib.dumps(
    dict(archiveVersion="1", classes={}, objectVersion="56", objects=objects, rootObject=project)))
