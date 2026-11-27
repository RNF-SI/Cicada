import { Routes } from '@angular/router';
import { LoginComponent } from './login.component';
import { RegisterComponent } from './register.component';
import { RegistrationPendingComponent } from './registration-pending.component';
import { ForgotPasswordComponent } from './forgot-password.component';
import { ResetPasswordComponent } from './reset-password.component';
import { SsoRetourComponent } from './sso-retour.component';
import { connexionLocaleGuard } from '../../core/guards/auth.guard';
import { inscriptionLocaleGuard } from '../../core/guards/inscription.guard';

export const AUTH_ROUTES: Routes = [
  {
    path: 'login',
    component: LoginComponent
  },
  {
    path: 'register',
    component: RegisterComponent,
    // #724 — inscription confiée à une plateforme externe : on y renvoie.
    canActivate: [connexionLocaleGuard, inscriptionLocaleGuard]
  },
  {
    path: 'forgot-password',
    component: ForgotPasswordComponent,
    canActivate: [connexionLocaleGuard]
  },
  {
    path: 'reset-password',
    component: ResetPasswordComponent,
    canActivate: [connexionLocaleGuard]
  },
  {
    // #690 — retour d'un fournisseur d'identité (Keycloak…).
    path: 'retour',
    component: SsoRetourComponent
  },
  {
    path: 'registration-pending',
    component: RegistrationPendingComponent
  }
];
