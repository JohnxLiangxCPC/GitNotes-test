#import <UIKit/UIKit.h>
extern int run_probe(void);

@interface Probe : UIResponder <UIApplicationDelegate>
@property(strong, nonatomic) UIWindow *window;
@end

@implementation Probe
- (BOOL)application:(UIApplication *)app didFinishLaunchingWithOptions:(NSDictionary *)opts {
    self.window = [[UIWindow alloc] initWithFrame:UIScreen.mainScreen.bounds];
    self.window.rootViewController = [UIViewController new];
    [self.window makeKeyAndVisible];
    NSDictionary *env = NSProcessInfo.processInfo.environment;
    NSString *result = run_probe() ? @"pass" : @"fail";
    NSString *text = [NSString stringWithFormat:@"%@ %@ %d", result, env[@"PROBE_NONCE"], NSProcessInfo.processInfo.processIdentifier];
    NSURL *docs = [NSFileManager.defaultManager URLsForDirectory:NSDocumentDirectory inDomains:NSUserDomainMask].firstObject;
    [text writeToURL:[docs URLByAppendingPathComponent:@"receipt"] atomically:YES encoding:NSUTF8StringEncoding error:nil];
    return YES;
}
@end

int main(int argc, char *argv[]) {
    @autoreleasepool {
        return UIApplicationMain(argc, argv, nil, NSStringFromClass(Probe.class));
    }
}
