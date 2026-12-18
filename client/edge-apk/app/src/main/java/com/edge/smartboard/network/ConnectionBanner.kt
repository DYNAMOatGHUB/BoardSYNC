package com.edge.smartboard.network

import androidx.compose.animation.AnimatedVisibility
import androidx.compose.animation.expandVertically
import androidx.compose.animation.shrinkVertically
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.*
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CloudDone
import androidx.compose.material.icons.filled.CloudOff
import androidx.compose.material3.*
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp

/** Thin bar across the top of every screen: red while the server can't be reached, green briefly when it's back. */
@Composable
fun ConnectionBanner(status: ConnectionStatus, onRetry: () -> Unit) {
    val offline = status.state == ServerState.OFFLINE
    AnimatedVisibility(visible = offline || status.justReconnected, enter = expandVertically(), exit = shrinkVertically()) {
        val bg = if (offline) Color(0xFFB3261E) else Color(0xFF0A8A1F)
        Row(
            Modifier
                .fillMaxWidth()
                .background(bg)
                .padding(horizontal = 16.dp, vertical = 8.dp),
            verticalAlignment = Alignment.CenterVertically
        ) {
            Icon(if (offline) Icons.Default.CloudOff else Icons.Default.CloudDone, null, tint = Color.White, modifier = Modifier.size(20.dp))
            Spacer(Modifier.width(10.dp))
            Column(Modifier.weight(1f)) {
                Text(
                    if (offline) "Can't connect to the server" else "Connected to the server again",
                    color = Color.White, fontWeight = FontWeight.Bold, fontSize = 14.sp
                )
                if (offline) Text(
                    "${status.server} is not responding. Retrying automatically; recordings wait and upload when it's back.",
                    color = Color.White.copy(alpha = 0.9f), fontSize = 12.sp
                )
            }
            if (offline) {
                Spacer(Modifier.width(8.dp))
                OutlinedButton(
                    onClick = onRetry,
                    colors = ButtonDefaults.outlinedButtonColors(contentColor = Color.White),
                    border = androidx.compose.foundation.BorderStroke(1.dp, Color.White.copy(alpha = 0.7f)),
                    contentPadding = PaddingValues(horizontal = 12.dp, vertical = 4.dp)
                ) { Text("Retry", fontSize = 13.sp) }
            }
        }
    }
}
