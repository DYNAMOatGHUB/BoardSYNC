package com.edge.smartboard.viewmodel

import androidx.lifecycle.ViewModel
import androidx.lifecycle.viewModelScope
import com.edge.smartboard.models.CreateUserRequest
import com.edge.smartboard.models.UserInfo
import com.edge.smartboard.repository.EdgeRepository
import dagger.hilt.android.lifecycle.HiltViewModel
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.launch
import javax.inject.Inject

data class AdminAccountsState(
    val users: List<UserInfo> = emptyList(),
    val currentEmail: String = "",
    val isLoading: Boolean = false,
    val error: String? = null,
    val message: String? = null
)

/** Login accounts on the server (teachers and admins). Only admins can use these calls. */
@HiltViewModel
class AdminViewModel @Inject constructor(
    private val repository: EdgeRepository
) : ViewModel() {

    private val _state = MutableStateFlow(AdminAccountsState())
    val state: StateFlow<AdminAccountsState> = _state.asStateFlow()

    init {
        refresh()
    }

    fun refresh() {
        viewModelScope.launch {
            _state.value = _state.value.copy(
                isLoading = true,
                currentEmail = repository.getCurrentUser()?.email.orEmpty()
            )
            val result = repository.listUsers()
            _state.value = _state.value.copy(
                users = result.getOrNull() ?: _state.value.users,
                isLoading = false,
                error = result.exceptionOrNull()?.message
            )
        }
    }

    /** Returns through [onDone] whether the account was created, so the dialog can close. */
    fun createUser(request: CreateUserRequest, onDone: (Boolean) -> Unit) {
        viewModelScope.launch {
            val result = repository.createUser(request)
            _state.value = _state.value.copy(
                error = result.exceptionOrNull()?.message,
                message = result.getOrNull()?.let { "Created ${it.email} (${it.role})" }
            )
            onDone(result.isSuccess)
            if (result.isSuccess) refresh()
        }
    }

    fun deleteUser(email: String) {
        viewModelScope.launch {
            val result = repository.deleteUser(email)
            _state.value = _state.value.copy(
                error = result.exceptionOrNull()?.message,
                message = if (result.isSuccess) "Deleted $email" else null
            )
            if (result.isSuccess) refresh()
        }
    }
}
