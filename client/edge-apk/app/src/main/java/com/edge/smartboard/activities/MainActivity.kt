package com.edge.smartboard.activities

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.animation.*
import androidx.compose.animation.core.*
import androidx.compose.foundation.background
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.*
import androidx.compose.material.icons.outlined.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import com.edge.smartboard.theme.ThemeManager
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.*
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.hilt.navigation.compose.hiltViewModel
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import androidx.navigation.NavType
import androidx.navigation.compose.*
import androidx.navigation.navArgument
import com.edge.smartboard.navigation.*
import com.edge.smartboard.theme.*
import com.edge.smartboard.ui.aistatus.AiStatusScreen
import com.edge.smartboard.ui.admin.AdminDashboardScreen
import com.edge.smartboard.ui.audio.AudioScreen
import com.edge.smartboard.ui.capture.CaptureScreen
import com.edge.smartboard.ui.dashboard.DashboardScreen
import com.edge.smartboard.ui.history.HistoryScreen
import com.edge.smartboard.ui.live.LiveProcessScreen
import com.edge.smartboard.ui.login.LoginScreen
import com.edge.smartboard.ui.notifications.NotificationsScreen
import com.edge.smartboard.ui.reports.ReportsScreen
import com.edge.smartboard.ui.session.SessionScreen
import com.edge.smartboard.ui.settings.SettingsScreen
import com.edge.smartboard.ui.upload.UploadScreen
import com.edge.smartboard.ui.teacher.TeacherAnalysisScreen
import com.edge.smartboard.viewmodel.AuthViewModel
import dagger.hilt.android.AndroidEntryPoint
import com.edge.smartboard.network.ConnectionBanner
import com.edge.smartboard.network.ConnectionMonitor
import javax.inject.Inject

@AndroidEntryPoint
class MainActivity : ComponentActivity() {

    @Inject lateinit var connectionMonitor: ConnectionMonitor

    // Watch the server only while the app is on screen (no battery use in the background).
    override fun onStart() {
        super.onStart()
        connectionMonitor.start()
    }

    override fun onStop() {
        connectionMonitor.stop()
        super.onStop()
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        enableEdgeToEdge()

        // Remember the chosen theme between launches; a fresh install follows the system setting.
        val prefs = getSharedPreferences("ui_prefs", MODE_PRIVATE)
        val savedMode = runCatching {
            ThemeMode.valueOf(prefs.getString("theme_mode", null) ?: ThemeMode.AUTO.name)
        }.getOrDefault(ThemeMode.AUTO)

        setContent {
            val themeManager = remember { ThemeManager(savedMode) }
            LaunchedEffect(themeManager) {
                snapshotFlow { themeManager.mode }.collect { mode ->
                    prefs.edit().putString("theme_mode", mode.name).apply()
                }
            }
            EdgeSmartboardTheme(themeManager = themeManager) {
                EdgeSmartboardApp(connectionMonitor)
            }
        }
    }
}

@Composable
fun EdgeSmartboardApp(connectionMonitor: ConnectionMonitor) {
    val connection by connectionMonitor.status.collectAsStateWithLifecycle()
    val navController = rememberNavController()
    val authViewModel: AuthViewModel = hiltViewModel()
    // null until the saved login has been read. Deciding the start screen before that made the
    // login screen flash and then rebuilt the whole navigation graph when the token arrived.
    val isLoggedIn by authViewModel.isLoggedIn.collectAsStateWithLifecycle()
    val navBackStack by navController.currentBackStackEntryAsState()
    val currentRoute = navBackStack?.destination?.route

    if (isLoggedIn == null) {
        Box(
            Modifier
                .fillMaxSize()
                .background(MaterialTheme.colorScheme.background)
        )
        return
    }
    // Chosen once; later login/logout navigates explicitly instead of swapping the graph.
    val startDestination = remember { if (isLoggedIn == true) Screen.Capture.route else Screen.Login.route }

    // The app has one screen after sign-in (choose subject, then record or upload): no tabs, no menus.
    Scaffold(containerColor = MaterialTheme.colorScheme.background) { padding ->
      Column(Modifier.padding(padding)) {
        ConnectionBanner(connection, onRetry = { connectionMonitor.retry() })
        NavHost(
            navController    = navController,
            startDestination = startDestination,
            modifier         = Modifier.weight(1f),
            enterTransition  = { fadeIn(tween(180)) },
            exitTransition   = { fadeOut(tween(120)) }
        ) {
            composable(Screen.Login.route) {
                LoginScreen(
                    onLoginSuccess = {
                        navController.navigate(Screen.Capture.route) {
                            popUpTo(Screen.Login.route) { inclusive = true }
                        }
                    }
                )
            }

            composable(Screen.Capture.route) {
                CaptureScreen(
                    onSignOut = {
                        authViewModel.logout()
                        navController.navigate(Screen.Login.route) {
                            popUpTo(0) { inclusive = true }
                        }
                    }
                )
            }
        }
      }
    }
}

@Composable
fun EdgeBottomNavBar(
    currentRoute: String?,
    onNavigate: (String) -> Unit
) {
    // Plain words a teacher would use; every label is always visible.
    val items = listOf(
        BottomNavItem("Home",     Screen.Dashboard.route,       Icons.Outlined.Home,       Icons.Filled.Home),
        BottomNavItem("Record",   Screen.Capture.route,         Icons.Outlined.Videocam,   Icons.Filled.Videocam),
        BottomNavItem("Teachers", Screen.TeacherAnalysis.route, Icons.Outlined.People,     Icons.Filled.People),
        BottomNavItem("Reports",  "reports/all",                Icons.Outlined.Assessment, Icons.Filled.Assessment),
        BottomNavItem("Settings", Screen.Settings.route,        Icons.Outlined.Settings,   Icons.Filled.Settings),
    )

    Column {
        HorizontalDivider(color = MaterialTheme.colorScheme.outlineVariant, thickness = 1.dp)
        NavigationBar(
            containerColor = MaterialTheme.colorScheme.surface,
            tonalElevation = 0.dp
        ) {
            items.forEach { item ->
                val selected = currentRoute == item.route ||
                    (item.route == "reports/all" && currentRoute == Screen.Reports.route)
                NavigationBarItem(
                    selected = selected,
                    onClick  = { if (!selected) onNavigate(item.route) },
                    icon     = { Icon(if (selected) item.selectedIcon else item.icon, contentDescription = null) },
                    label    = {
                        Text(
                            item.label,
                            style = MaterialTheme.typography.labelMedium,
                            fontWeight = if (selected) FontWeight.SemiBold else FontWeight.Normal
                        )
                    },
                    alwaysShowLabel = true,
                    colors = NavigationBarItemDefaults.colors(
                        selectedIconColor   = MaterialTheme.colorScheme.onPrimaryContainer,
                        selectedTextColor   = MaterialTheme.colorScheme.primary,
                        indicatorColor      = MaterialTheme.colorScheme.primaryContainer,
                        unselectedIconColor = MaterialTheme.colorScheme.onSurfaceVariant,
                        unselectedTextColor = MaterialTheme.colorScheme.onSurfaceVariant
                    )
                )
            }
        }
    }
}

data class BottomNavItem(
    val label: String,
    val route: String,
    val icon: ImageVector,
    val selectedIcon: ImageVector
)
