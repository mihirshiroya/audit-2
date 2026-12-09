
import { createSlice, createAsyncThunk,type PayloadAction } from '@reduxjs/toolkit';
import type { AuthState, LoginRequest, RegisterRequest, GoogleAuthRequest, User } from '../../types';
import { authApi } from '../../api/auth';
import { apiErrorMessage } from '../../api/errors';

const initialState: AuthState = {
  user: null,
  isAuthenticated: false,
  isLoading: false,
};

const createAuthThunk = createAsyncThunk.withTypes<{ rejectValue: string }>();
export const loginUser = createAuthThunk(
  'auth/login',
  async (data: LoginRequest, { rejectWithValue }) => {
    try {
      const response = await authApi.login(data);
      return response;
    } catch (error) {
      return rejectWithValue(apiErrorMessage(error, 'Login failed'));
    }
  }
);

export const registerUser = createAuthThunk(
  'auth/register',
  async (data: RegisterRequest, { rejectWithValue }) => {
    try {
      const response = await authApi.register(data);
      return response;
    } catch (error) {
      return rejectWithValue(apiErrorMessage(error, 'Registration failed'));
    }
  }
);

export const googleAuth = createAuthThunk(
  'auth/googleAuth',
  async (data: GoogleAuthRequest, { rejectWithValue }) => {
    try {
      const response = await authApi.googleRegisterLogin(data);
      return response;
    } catch (error) {
      return rejectWithValue(apiErrorMessage(error, 'Google authentication failed'));
    }
  }
);

export const logoutUser = createAuthThunk(
  'auth/logout',
  async (logoutAll: boolean = false, { rejectWithValue }) => {
    try {
      if (logoutAll) {
        await authApi.logoutAll();
      } else {
        await authApi.logout();
      }
      return true;
    } catch (error) {
      return rejectWithValue(apiErrorMessage(error, 'Logout failed'));
    }
  }
);


export const getProfile = createAuthThunk(
  'auth/getProfile',
  async (_, { rejectWithValue }) => {
    try {
      const response = await authApi.getProfile();
      if (!response.data?.user) return rejectWithValue('Profile response was incomplete');
      return response.data.user;
    } catch (error) {
      return rejectWithValue(apiErrorMessage(error, 'Failed to fetch profile'));
    }
  }
);

const authSlice = createSlice({
  name: 'auth',
  initialState,
  reducers: {
    setCredentials: (state, action: PayloadAction<{ user: User}>) => {
      const { user } = action.payload;
      state.user = user;
      state.isAuthenticated = true;
    },
    updateUser: (state, action: PayloadAction<User>) => {
      state.user = action.payload;
    },
    clearAuth: (state) => {
      state.user = null;
      state.isAuthenticated = false;
    },
    setLoading: (state, action: PayloadAction<boolean>) => {
      state.isLoading = action.payload;
    },
  },
  extraReducers: (builder) => {
    builder
      .addCase(loginUser.pending, (state) => {
        state.isLoading = true;
      })
      .addCase(loginUser.fulfilled, (state, action) => {
        state.isLoading = false;
        state.user = action.payload.data.user;
        state.isAuthenticated = true;
      })
      .addCase(loginUser.rejected, (state) => {
        state.isLoading = false;
      })
      .addCase(registerUser.pending, (state) => {
        state.isLoading = true;
      })
      .addCase(registerUser.fulfilled, (state, action) => {
        state.isLoading = false;
        state.user = action.payload.data.user;
        state.isAuthenticated = true;
      })
      .addCase(registerUser.rejected, (state) => {
        state.isLoading = false;
      })
      .addCase(googleAuth.pending, (state) => {
        state.isLoading = true;
      })
      .addCase(googleAuth.fulfilled, (state, action) => {
        state.isLoading = false;
        state.user = action.payload.data.user;
        state.isAuthenticated = true;
      })
      .addCase(googleAuth.rejected, (state) => {
        state.isLoading = false;
      })
      .addCase(logoutUser.fulfilled, (state) => {
        state.user = null;
        state.isAuthenticated = false;
      })
      .addCase(getProfile.fulfilled, (state, action) => {
        state.user = action.payload;
      });
  },
});

export const { setCredentials, updateUser, clearAuth, setLoading } = authSlice.actions;
export default authSlice.reducer;
