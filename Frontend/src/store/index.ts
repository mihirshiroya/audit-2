import { combineReducers, configureStore } from '@reduxjs/toolkit';
import { persistStore, persistReducer } from 'redux-persist';
import storage from 'redux-persist/lib/storage';
import authReducer from './slices/authSlice';

const reducers = combineReducers({ auth: authReducer });
const persisted = persistReducer({
  key: 'root',
  storage,
  whitelist: ['auth'],
  migrate: async state => {
    if (!state) return state;
    // Earlier versions persisted an admin slice alongside authentication.
    const { auth, _persist } = state as typeof state & { auth?: ReturnType<typeof authReducer> };
    return auth ? { auth, _persist } : { _persist };
  },
}, reducers);

export const store = configureStore({
  reducer: persisted,
  middleware: getDefaultMiddleware => getDefaultMiddleware({
    serializableCheck: { ignoredActions: ['persist/PERSIST', 'persist/REHYDRATE'] },
  }),
});

export const persistor = persistStore(store);
export type RootState = ReturnType<typeof store.getState>;
export type AppDispatch = typeof store.dispatch;
