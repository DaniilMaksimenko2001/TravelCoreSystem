using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class NavigationMenu : UserControl
    {
        public NavigationMenu()
        {
            InitializeComponent();
        }

        private void OpenClientsPage(object sender, RoutedEventArgs e)
        {
            MainWindow mainWindow = (MainWindow)Application.Current.MainWindow;
            mainWindow.MainFrame.Navigate(new ClientsPage());
        }

        private void OpenCountriesPage(object sender, RoutedEventArgs e)
        {
            MainWindow mainWindow = (MainWindow)Application.Current.MainWindow;
            mainWindow.MainFrame.Navigate(new CountriesPage());
        }

        private void OpenMainPage(object sender, RoutedEventArgs e)
        {
            MainWindow mainWindow = (MainWindow)Application.Current.MainWindow;
            mainWindow.MainFrame.Navigate(new MainPage());
        }
        public void ApplyRole()
        {
            UserMenuItem.Header = Session.Username ?? "Пользователь";
            UserMenuItem.ToolTip = Session.Role;

            // роли подставьте те, что реально лежат в JWT на backend
            CountriesMenuItem.Visibility = Session.IsInRole("admin")
                ? Visibility.Visible : Visibility.Collapsed;

            PaymentsMenuItem.Visibility = Session.IsInRole("admin", "accountant")
                ? Visibility.Visible : Visibility.Collapsed;
        }

        private void Logout_Click(object sender, RoutedEventArgs e) => AuthService.Logout();
    }
}
